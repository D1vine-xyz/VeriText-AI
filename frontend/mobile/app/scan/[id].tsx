import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Platform,
  Pressable,
  RefreshControl,
  Share,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { router, useLocalSearchParams, type Href } from "expo-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Svg, { Circle } from "react-native-svg";
import {
  ArrowLeft,
  Check,
  CheckCircle2,
  Copy,
  FileText,
  GitCompareArrows,
  KeyRound,
  ScanSearch,
  Share2,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Star,
} from "lucide-react-native";
import {
  fetchScanDetailApi,
  saveTeacherReviewApi,
  togglePinScanApi,
} from "../../src/api/history";
import type {
  AuthorshipTier,
  ReviewStatus,
  SentenceResult,
} from "../../src/api/types";
import {
  AppButton,
  Card,
  Divider,
  ErrorState,
  LoadingBlock,
  ScreenContainer,
  SectionHeader,
  StatusBadge,
  TextField,
} from "../../src/components/ui/Primitives";
import { isTeacherUser, useAuthStore } from "../../src/stores/authStore";
import { RADIUS, SPACING, useAppTheme } from "../../src/theme/theme";
import {
  formatCompactDate,
  formatNumber,
  formatPercent,
  getAuthorshipTierLabel,
  getLanguageLabel,
  getReviewStatusMeta,
  getRiskMeta,
  stripLeadingSymbols,
  type SemanticTone,
} from "../../src/utils/formatters";
import { downloadAndSharePdfReport } from "../../src/utils/pdfShare";

const DEFAULT_TEACHER_TEMPLATES = [
  "Nội dung đạt yêu cầu tự chủ học thuật, lập luận mạch lạc.",
  "Cần viết lại các câu đánh dấu đỏ bằng văn phong cá nhân và bổ sung ví dụ thực tế.",
  "Vui lòng bổ sung trích dẫn nguồn học thuật chuẩn cho phần tổng quan.",
  "Đề nghị sinh viên trao đổi trực tiếp để giải trình quá trình viết bài.",
];

const REVIEW_OPTIONS: { value: Exclude<ReviewStatus, "">; label: string; tone: SemanticTone }[] = [
  { value: "approved", label: "Đạt yêu cầu", tone: "success" },
  { value: "revise", label: "Cần chỉnh sửa", tone: "warning" },
  { value: "interview", label: "Yêu cầu giải trình", tone: "danger" },
];

function resolveTierDisplay(tier: AuthorshipTier | string | null | undefined): string {
  if (!tier) return "Chưa phân loại";
  if (typeof tier === "string") return getAuthorshipTierLabel(tier);
  if (tier.label_vi) return stripLeadingSymbols(tier.label_vi);
  return getAuthorshipTierLabel(tier.code);
}

function getAiTone(prob: number): SemanticTone {
  if (prob >= 0.7) return "danger";
  if (prob >= 0.45) return "warning";
  return "success";
}

function getSeverityColorName(severity: string): SemanticTone {
  if (severity === "high") return "danger";
  if (severity === "medium") return "warning";
  if (severity === "ok") return "success";
  return "info";
}

function ScoreGauge({
  aiProbability,
  size = 96,
}: {
  aiProbability: number;
  size?: number;
}) {
  const theme = useAppTheme();
  const clamped = Math.max(0, Math.min(1, Number(aiProbability) || 0));
  const strokeWidth = 8;
  const radius = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;
  const offset = circumference * (1 - clamped);
  const tone = getAiTone(clamped);
  const strokeColor =
    tone === "danger"
      ? theme.danger
      : tone === "warning"
      ? theme.warning
      : theme.success;

  return (
    <View style={[styles.gaugeBox, { width: size, height: size }]}>
      <Svg width={size} height={size}>
        <Circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          stroke={theme.border}
          strokeWidth={strokeWidth}
          fill="none"
        />
        <Circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          stroke={strokeColor}
          strokeWidth={strokeWidth}
          strokeDasharray={`${circumference} ${circumference}`}
          strokeDashoffset={offset}
          strokeLinecap="round"
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
          fill="none"
        />
      </Svg>
      <View style={styles.gaugeCenter}>
        <Text style={[styles.gaugePct, { color: strokeColor }]}>
          {Math.round(clamped * 100)}%
        </Text>
        <Text style={[styles.gaugeLabel, { color: theme.textMuted }]}>AI</Text>
      </View>
    </View>
  );
}

export default function ScanDetailScreen() {
  const theme = useAppTheme();
  const queryClient = useQueryClient();
  const { id } = useLocalSearchParams<{ id: string }>();
  const scanId = useMemo(() => {
    const n = Number(id);
    return Number.isInteger(n) && n > 0 ? n : 0;
  }, [id]);

  const user = useAuthStore((s) => s.user);
  const token = useAuthStore((s) => s.token);
  const isAuthenticated = Boolean(user && token);
  const teacherMode = isTeacherUser(user);

  const [pdfLoading, setPdfLoading] = useState(false);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const [reviewStatus, setReviewStatus] = useState<ReviewStatus>("");
  const [teacherNote, setTeacherNote] = useState("");
  const [reviewSuccessMsg, setReviewSuccessMsg] = useState<string | null>(null);
  const [reviewErrorMsg, setReviewErrorMsg] = useState<string | null>(null);
  const [sentenceFilter, setSentenceFilter] = useState<"all" | "flagged">("all");
  const [copiedCode, setCopiedCode] = useState(false);

  const scanQuery = useQuery({
    queryKey: ["scan", scanId],
    queryFn: () => fetchScanDetailApi(scanId),
    enabled: isAuthenticated && scanId > 0,
  });

  const syncedIdRef = useRef<number | null>(null);
  useEffect(() => {
    const data = scanQuery.data;
    if (data && syncedIdRef.current !== data.id) {
      syncedIdRef.current = data.id;
      setReviewStatus(data.review_status || "");
      setTeacherNote(data.teacher_note || "");
      setReviewSuccessMsg(null);
    }
  }, [scanQuery.data]);

  const pinMutation = useMutation({
    mutationFn: (nextPinned: boolean) => togglePinScanApi(scanId, nextPinned),
    onSuccess: () => {
      setPdfError(null);
      queryClient.invalidateQueries({ queryKey: ["scan", scanId] });
      queryClient.invalidateQueries({ queryKey: ["history"] });
    },
    onError: (err: unknown) => {
      setPdfError(
        err instanceof Error ? err.message : "Không thể cập nhật trạng thái ghim."
      );
    },
  });

  const saveReviewMutation = useMutation({
    mutationFn: (payload: {
      review_status: ReviewStatus;
      teacher_note: string;
      class_code?: string;
    }) => saveTeacherReviewApi(scanId, payload),
    onSuccess: (res) => {
      setReviewErrorMsg(null);
      setReviewSuccessMsg(
        res.message || "Đã lưu đánh giá và đồng bộ 2 chiều với Lớp học & PDF QR."
      );
      queryClient.invalidateQueries({ queryKey: ["scan", scanId] });
      queryClient.invalidateQueries({ queryKey: ["history"] });
      queryClient.invalidateQueries({ queryKey: ["drive-assignment"] });
      queryClient.invalidateQueries({ queryKey: ["notifications-summary"] });
    },
    onError: (err: unknown) => {
      const msg =
        err instanceof Error ? err.message : "Không thể lưu nhận xét giảng viên.";
      setReviewSuccessMsg(null);
      setReviewErrorMsg(msg);
    },
  });

  const handleBack = useCallback(() => {
    if (router.canGoBack()) {
      router.back();
    } else {
      router.replace("/(tabs)/history" as Href);
    }
  }, []);

  const handleSharePdf = useCallback(async () => {
    setPdfError(null);
    setPdfLoading(true);
    try {
      await downloadAndSharePdfReport(scanId);
    } catch (err: unknown) {
      const msg =
        err instanceof Error ? err.message : "Không thể tải Biên bản PDF.";
      setPdfError(msg);
    } finally {
      setPdfLoading(false);
    }
  }, [scanId]);

  const handleCopyAuditCode = useCallback(async (code: string) => {
    if (!code) return;
    if (
      Platform.OS === "web" &&
      typeof navigator !== "undefined" &&
      navigator.clipboard
    ) {
      await navigator.clipboard.writeText(code).catch(() => undefined);
      setCopiedCode(true);
      setTimeout(() => setCopiedCode(false), 1800);
      return;
    }
    try {
      await Share.share({
        message: code,
        title: "Mã chứng thực VeriText AI",
      });
      setCopiedCode(true);
      setTimeout(() => setCopiedCode(false), 1800);
    } catch {
      // Người dùng hủy chia sẻ
    }
  }, []);

  const renderTopBar = (isPinned?: boolean) => (
    <View style={styles.topBar}>
      <Pressable
        onPress={handleBack}
        style={({ pressed }) => [
          styles.backBtn,
          {
            backgroundColor: theme.card,
            borderColor: theme.border,
            opacity: pressed ? 0.75 : 1,
          },
        ]}
      >
        <ArrowLeft size={18} color={theme.text} />
      </Pressable>
      <View style={styles.flex1}>
        <Text numberOfLines={1} style={[styles.topTitle, { color: theme.text }]}>
          Chi tiết kiểm định #{id || "--"}
        </Text>
      </View>
      {scanQuery.data ? (
        <Pressable
          onPress={() => pinMutation.mutate(!Boolean(isPinned))}
          disabled={pinMutation.isPending}
          style={[
            styles.backBtn,
            { backgroundColor: theme.card, borderColor: theme.border },
          ]}
        >
          <Star
            size={18}
            color={isPinned ? theme.warning : theme.textMuted}
            fill={isPinned ? theme.warning : "none"}
          />
        </Pressable>
      ) : null}
    </View>
  );

  // OPTION 2 GUARD: Khách chưa đăng nhập -> không bắn HTTP 401
  if (!isAuthenticated) {
    return (
      <ScreenContainer>
        {renderTopBar(false)}
        <Card style={styles.stateCard}>
          <View
            style={[
              styles.iconBox,
              { backgroundColor: theme.secondaryBg, borderColor: theme.border },
            ]}
          >
            <KeyRound size={22} color={theme.text} />
          </View>
          <Text style={[styles.stateTitle, { color: theme.text }]}>
            Yêu cầu đăng nhập
          </Text>
          <Text style={[styles.stateDesc, { color: theme.textSub }]}>
            Đăng nhập tài khoản Sinh viên hoặc Giảng viên để truy xuất chi tiết
            lượt quét #{id}, XAI và Biên bản PDF QR từ SQL Server.
          </Text>
          <AppButton
            label="Đăng nhập ngay"
            onPress={() => router.push("/auth" as Href)}
            style={styles.stateBtn}
          />
        </Card>
      </ScreenContainer>
    );
  }

  if (scanId <= 0) {
    return (
      <ScreenContainer>
        {renderTopBar(false)}
        <ErrorState
          title="Mã lượt quét không hợp lệ"
          message="Không xác định được ID bản ghi cần xem."
          onRetry={handleBack}
        />
      </ScreenContainer>
    );
  }

  if (scanQuery.isLoading && !scanQuery.data) {
    return (
      <ScreenContainer>
        {renderTopBar(false)}
        <LoadingBlock message="Đang tải hồ sơ kiểm định từ SQL Server..." />
      </ScreenContainer>
    );
  }

  if (scanQuery.isError || !scanQuery.data) {
    const errMsg =
      scanQuery.error instanceof Error
        ? scanQuery.error.message
        : "Không tìm thấy lượt quét hoặc bạn không có quyền xem.";
    return (
      <ScreenContainer>
        {renderTopBar(false)}
        <ErrorState message={errMsg} onRetry={() => scanQuery.refetch()} />
      </ScreenContainer>
    );
  }

  const scan = scanQuery.data;
  const xai = scan.xai_metrics || scan.details?.xai_metrics || null;
  const bypass = scan.bypass_report || scan.details?.bypass_report || null;
  const ocr = scan.ocr_report || scan.details?.ocr_report || null;
  const sentences: SentenceResult[] = scan.details?.sentences || [];
  const filteredSentences =
    sentenceFilter === "flagged"
      ? sentences.filter(
          (s) => s.highlight_color === "red" || s.highlight_color === "yellow"
        )
      : sentences;

  const aiTone = getAiTone(scan.ai_probability);
  const reviewMeta = scan.review_status
    ? getReviewStatusMeta(scan.review_status)
    : null;
  const teacherTemplates =
    user?.preferences?.quick_comment_templates &&
    user.preferences.quick_comment_templates.length > 0
      ? user.preferences.quick_comment_templates
      : DEFAULT_TEACHER_TEMPLATES;

  return (
    <ScreenContainer
      refreshControl={
        <RefreshControl
          refreshing={scanQuery.isRefetching}
          onRefresh={() => {
            void scanQuery.refetch();
          }}
          tintColor={theme.text}
          colors={[theme.text]}
        />
      }
    >
      {renderTopBar(scan.is_pinned)}

      {/* Verdict Hero Card */}
      <Card style={styles.heroCard}>
        <View style={styles.heroTopRow}>
          <ScoreGauge aiProbability={scan.ai_probability} />

          <View style={styles.heroMainInfo}>
            <Text style={[styles.docTitle, { color: theme.text }]}>
              {stripLeadingSymbols(scan.title) || `Lượt quét #${scan.id}`}
            </Text>

            <View style={styles.badgeWrap}>
              <StatusBadge label={scan.verdict || scan.label} tone={aiTone} />
              {reviewMeta ? (
                <StatusBadge label={reviewMeta.label} tone={reviewMeta.tone} />
              ) : null}
            </View>

            <Text style={[styles.tierText, { color: theme.textSub }]}>
              Phân tầng: {resolveTierDisplay(scan.authorship_tier)}
            </Text>
          </View>
        </View>

        <Divider />

        <View style={styles.metaGrid}>
          <View style={styles.metaRow}>
            <Text style={[styles.metaKey, { color: theme.textMuted }]}>
              Ngôn ngữ
            </Text>
            <Text style={[styles.metaVal, { color: theme.text }]}>
              {getLanguageLabel(scan.language)}
            </Text>
          </View>
          {scan.preset_used || scan.details?.preset_used ? (
            <View style={styles.metaRow}>
              <Text style={[styles.metaKey, { color: theme.textMuted }]}>
                Thể loại kiểm tra AI
              </Text>
              <Text style={[styles.metaVal, { color: theme.text }]}>
                {scan.preset_used || scan.details?.preset_used}
              </Text>
            </View>
          ) : null}
          <View style={styles.metaRow}>
            <Text style={[styles.metaKey, { color: theme.textMuted }]}>
              Độ tin cậy
            </Text>
            <Text style={[styles.metaVal, { color: theme.text }]}>
              {scan.confidence || "--"} (Human{" "}
              {formatPercent(scan.human_probability, 1)})
            </Text>
          </View>
          <View style={styles.metaRow}>
            <Text style={[styles.metaKey, { color: theme.textMuted }]}>
              Quy mô / Thời gian
            </Text>
            <Text style={[styles.metaVal, { color: theme.text }]}>
              {formatNumber(scan.word_count)} từ |{" "}
              {formatNumber(scan.inference_time_ms)} ms
            </Text>
          </View>
          <View style={styles.metaRow}>
            <Text style={[styles.metaKey, { color: theme.textMuted }]}>
              Tác giả / Thời điểm
            </Text>
            <Text style={[styles.metaVal, { color: theme.text }]}>
              {scan.author_name || "Cá nhân"} |{" "}
              {formatCompactDate(scan.timestamp)}
            </Text>
          </View>
          {scan.class_code ? (
            <View style={styles.metaRow}>
              <Text style={[styles.metaKey, { color: theme.textMuted }]}>
                Mã lớp học phần
              </Text>
              <Text style={[styles.metaVal, { color: theme.text }]}>
                {scan.class_code}
              </Text>
            </View>
          ) : null}
          {scan.audit_code ? (
            <View style={styles.metaRow}>
              <Text style={[styles.metaKey, { color: theme.textMuted }]}>
                Mã chứng thực QR
              </Text>
              <Pressable
                onPress={() => handleCopyAuditCode(scan.audit_code)}
                style={styles.auditCodeBtn}
              >
                <Text
                  style={[
                    styles.auditCodeText,
                    { color: theme.info },
                  ]}
                >
                  {scan.audit_code}
                </Text>
                {copiedCode ? (
                  <Check size={14} color={theme.success} />
                ) : (
                  <Copy size={14} color={theme.info} />
                )}
              </Pressable>
            </View>
          ) : null}
        </View>

        <View style={styles.heroBtnCol}>
          <AppButton
            label="Tải & Chia sẻ Biên bản PDF + QR"
            onPress={handleSharePdf}
            loading={pdfLoading}
            icon={<Share2 size={16} color={theme.primaryText} />}
          />
          <AppButton
            label="So sánh với phiên bản khác"
            variant="outline"
            onPress={() =>
              router.push({
                pathname: "/compare",
                params: { oldId: String(scan.id) },
              } as Href)
            }
            icon={<GitCompareArrows size={16} color={theme.text} />}
          />
        </View>

        {pdfError ? (
          <View
            style={[
              styles.inlineNotice,
              { backgroundColor: theme.dangerBg, borderColor: theme.dangerBorder },
            ]}
          >
            <Text style={[styles.inlineNoticeText, { color: theme.danger }]}>
              {pdfError}
            </Text>
          </View>
        ) : null}
      </Card>

      {/* Anti-Bypass Warning Banner */}
      {scan.has_bypass_warning ? (
        <Card
          style={{
            backgroundColor: theme.dangerBg,
            borderColor: theme.dangerBorder,
            gap: 8,
          }}
        >
          <View style={styles.bannerHead}>
            <ShieldAlert size={18} color={theme.danger} />
            <Text style={[styles.bannerTitle, { color: theme.danger }]}>
              Cảnh báo tiểu xảo Anti-Bypass
            </Text>
          </View>
          <Text style={[styles.bannerBody, { color: theme.text }]}>
            {bypass?.summary ||
              "Phát hiện ký tự ẩn, zero-width hoặc ký tự đồng tự nhằm né tránh bộ lọc AI."}
          </Text>
          {bypass ? (
            <View style={styles.badgeWrap}>
              {typeof bypass.zero_width_count === "number" ? (
                <StatusBadge
                  label={`Zero-width: ${bypass.zero_width_count}`}
                  tone="danger"
                />
              ) : null}
              {typeof bypass.homoglyph_count === "number" ? (
                <StatusBadge
                  label={`Homoglyph: ${bypass.homoglyph_count}`}
                  tone="danger"
                />
              ) : null}
              {typeof bypass.weird_space_count === "number" ? (
                <StatusBadge
                  label={`Khoảng trắng lạ: ${bypass.weird_space_count}`}
                  tone="warning"
                />
              ) : null}
            </View>
          ) : null}
        </Card>
      ) : null}

      {/* Short Text Warning (< 35 words) & Code-Switching Notes */}
      {(scan.short_text_warning || scan.xai_metrics?.short_text_warning) &&
      (scan.short_text_message || scan.xai_metrics?.short_text_message) ? (
        <Card
          style={{
            backgroundColor: theme.warningBg,
            borderColor: theme.warningBorder,
            gap: 6,
          }}
        >
          <View style={styles.bannerHead}>
            <ShieldAlert size={18} color={theme.warning} />
            <Text style={[styles.bannerTitle, { color: theme.warning }]}>
              Cảnh báo văn bản ngắn (&lt; 35 từ)
            </Text>
          </View>
          <Text style={[styles.bannerBody, { color: theme.textSub }]}>
            {scan.short_text_message || scan.xai_metrics?.short_text_message}
          </Text>
        </Card>
      ) : null}

      {scan.code_switching_note || scan.xai_metrics?.code_switching_note ? (
        <Card
          style={{
            backgroundColor: theme.infoBg,
            borderColor: theme.infoBorder,
            gap: 6,
          }}
        >
          <View style={styles.bannerHead}>
            <Sparkles size={18} color={theme.info} />
            <Text style={[styles.bannerTitle, { color: theme.info }]}>
              Chú thích định tuyến song ngữ
            </Text>
          </View>
          <Text style={[styles.bannerBody, { color: theme.textSub }]}>
            {scan.code_switching_note || scan.xai_metrics?.code_switching_note}
          </Text>
        </Card>
      ) : null}

      {/* OCR Notice */}
      {ocr?.ocr_used ? (
        <Card
          style={{
            backgroundColor: theme.infoBg,
            borderColor: theme.infoBorder,
            gap: 6,
          }}
        >
          <View style={styles.bannerHead}>
            <ScanSearch size={18} color={theme.info} />
            <Text style={[styles.bannerTitle, { color: theme.info }]}>
              Văn bản trích xuất qua OCR{" "}
              {ocr.source_extension ? `(${ocr.source_extension.toUpperCase()})` : ""}
            </Text>
          </View>
          <Text style={[styles.bannerBody, { color: theme.textSub }]}>
            {ocr.ocr_note ||
              `Đã xử lý OCR ${ocr.ocr_pages ?? 1}/${ocr.ocr_total_pages ?? 1} trang bằng EasyOCR + PyMuPDF.`}
          </Text>
        </Card>
      ) : null}

      {/* XAI Linguistic Evidence Card */}
      {xai || scan.burstiness_score !== null || scan.perplexity_score !== null ? (
        <Card style={styles.sectionCard}>
          <SectionHeader
            title="Bằng chứng ngôn ngữ học (XAI)"
            subtitle="Đo nhịp điệu câu, độ khó dự đoán từ và cụm từ khuôn mẫu"
          />

          <View style={styles.xaiGrid}>
            <View
              style={[
                styles.xaiTile,
                { backgroundColor: theme.bgSubtle, borderColor: theme.border },
              ]}
            >
              <Text style={[styles.xaiLabel, { color: theme.textMuted }]}>
                Burstiness
              </Text>
              <Text style={[styles.xaiNum, { color: theme.text }]}>
                {(
                  xai?.burstiness_score ??
                  scan.burstiness_score ??
                  0
                ).toFixed(1)}
              </Text>
              {xai?.burstiness_label ? (
                <Text
                  numberOfLines={1}
                  style={[styles.xaiSub, { color: theme.textSub }]}
                >
                  {stripLeadingSymbols(xai.burstiness_label)}
                </Text>
              ) : null}
            </View>

            <View
              style={[
                styles.xaiTile,
                { backgroundColor: theme.bgSubtle, borderColor: theme.border },
              ]}
            >
              <Text style={[styles.xaiLabel, { color: theme.textMuted }]}>
                Perplexity Proxy
              </Text>
              <Text style={[styles.xaiNum, { color: theme.text }]}>
                {(
                  xai?.perplexity_score ??
                  scan.perplexity_score ??
                  0
                ).toFixed(1)}
              </Text>
              {xai?.perplexity_label ? (
                <Text
                  numberOfLines={1}
                  style={[styles.xaiSub, { color: theme.textSub }]}
                >
                  {stripLeadingSymbols(xai.perplexity_label)}
                </Text>
              ) : null}
            </View>

            {xai ? (
              <>
                <View
                  style={[
                    styles.xaiTile,
                    { backgroundColor: theme.bgSubtle, borderColor: theme.border },
                  ]}
                >
                  <Text style={[styles.xaiLabel, { color: theme.textMuted }]}>
                    MATTR (Từ vựng)
                  </Text>
                  <Text style={[styles.xaiNum, { color: theme.text }]}>
                    {Number(xai.lexical_diversity || 0).toFixed(1)}%
                  </Text>
                  <Text style={[styles.xaiSub, { color: theme.textSub }]}>
                    TTR {Number(xai.ttr_score || 0).toFixed(1)}%
                  </Text>
                </View>

                <View
                  style={[
                    styles.xaiTile,
                    { backgroundColor: theme.bgSubtle, borderColor: theme.border },
                  ]}
                >
                  <Text style={[styles.xaiLabel, { color: theme.textMuted }]}>
                    Cụm sáo rỗng AI
                  </Text>
                  <Text style={[styles.xaiNum, { color: theme.text }]}>
                    {formatNumber(xai.ai_cliche_count)}
                  </Text>
                  <Text style={[styles.xaiSub, { color: theme.textSub }]}>
                    mẫu nhận diện
                  </Text>
                </View>
              </>
            ) : null}
          </View>

          {xai?.ai_cliches && xai.ai_cliches.length > 0 ? (
            <View style={styles.clicheWrap}>
              {xai.ai_cliches.slice(0, 8).map((c, idx) => (
                <View
                  key={`${c.phrase}-${idx}`}
                  style={[
                    styles.clichePill,
                    {
                      backgroundColor: theme.warningBg,
                      borderColor: theme.warningBorder,
                    },
                  ]}
                >
                  <Text style={[styles.clicheText, { color: theme.warning }]}>
                    &quot;{c.phrase}&quot; (x{c.count})
                  </Text>
                </View>
              ))}
            </View>
          ) : null}

          {xai?.explanation_bullets && xai.explanation_bullets.length > 0 ? (
            <View style={styles.bulletList}>
              {xai.explanation_bullets.map((b, idx) => (
                <View key={idx} style={styles.bulletRow}>
                  <View
                    style={[styles.bulletDot, { backgroundColor: theme.textMuted }]}
                  />
                  <Text style={[styles.bulletText, { color: theme.textSub }]}>
                    {stripLeadingSymbols(b)}
                  </Text>
                </View>
              ))}
            </View>
          ) : null}
        </Card>
      ) : null}

      {/* Section Breakdown Card */}
      {scan.section_breakdown && scan.section_breakdown.length >= 2 ? (
        <Card style={styles.sectionCard}>
          <SectionHeader
            title="Phân rã theo từng phần bài viết"
            subtitle="Đánh giá mức độ nghi vấn AI theo từng chương/mục"
          />
          <View style={styles.sectionList}>
            {scan.section_breakdown.map((sec, idx) => {
              const riskMeta = getRiskMeta(sec.risk_level);
              const barColor =
                riskMeta.tone === "danger"
                  ? theme.danger
                  : riskMeta.tone === "warning"
                  ? theme.warning
                  : theme.success;
              const pctWidth = Math.max(
                4,
                Math.min(100, Math.round((sec.ai_probability || 0) * 100))
              );
              return (
                <View
                  key={`${sec.heading}-${idx}`}
                  style={[
                    styles.secItem,
                    { backgroundColor: theme.bgSubtle, borderColor: theme.border },
                  ]}
                >
                  <View style={styles.secTop}>
                    <Text
                      numberOfLines={1}
                      style={[styles.secHeading, { color: theme.text }]}
                    >
                      {stripLeadingSymbols(sec.heading) || `Phần ${idx + 1}`}
                    </Text>
                    <StatusBadge
                      label={sec.ai_percentage || formatPercent(sec.ai_probability, 1)}
                      tone={riskMeta.tone}
                    />
                  </View>
                  <View
                    style={[styles.progressTrack, { backgroundColor: theme.border }]}
                  >
                    <View
                      style={[
                        styles.progressFill,
                        { width: `${pctWidth}%`, backgroundColor: barColor },
                      ]}
                    />
                  </View>
                  <Text style={[styles.secMeta, { color: theme.textMuted }]}>
                    {formatNumber(sec.sentence_count)} câu |{" "}
                    {formatNumber(sec.word_count)} từ | {riskMeta.label}
                  </Text>
                </View>
              );
            })}
          </View>
        </Card>
      ) : null}

      {/* Readability & Citations Strip */}
      {scan.readability_report ? (
        <Card style={styles.sectionCard}>
          <SectionHeader title="Chỉ số đọc hiểu & Trích dẫn" />
          <View style={styles.readGrid}>
            <View
              style={[
                styles.readItem,
                { backgroundColor: theme.bgSubtle, borderColor: theme.border },
              ]}
            >
              <Text style={[styles.xaiLabel, { color: theme.textMuted }]}>
                TB từ / câu
              </Text>
              <Text style={[styles.readVal, { color: theme.text }]}>
                {scan.readability_report.avg_sentence_words ?? "--"}
              </Text>
            </View>
            <View
              style={[
                styles.readItem,
                { backgroundColor: theme.bgSubtle, borderColor: theme.border },
              ]}
            >
              <Text style={[styles.xaiLabel, { color: theme.textMuted }]}>
                Thời gian đọc
              </Text>
              <Text style={[styles.readVal, { color: theme.text }]}>
                {scan.readability_report.reading_time_label || "--"}
              </Text>
            </View>
            <View
              style={[
                styles.readItem,
                { backgroundColor: theme.bgSubtle, borderColor: theme.border },
              ]}
            >
              <Text style={[styles.xaiLabel, { color: theme.textMuted }]}>
                Trích dẫn
              </Text>
              <Text style={[styles.readVal, { color: theme.text }]}>
                {formatNumber(scan.readability_report.citation_count)}
              </Text>
            </View>
            <View
              style={[
                styles.readItem,
                { backgroundColor: theme.bgSubtle, borderColor: theme.border },
              ]}
            >
              <Text style={[styles.xaiLabel, { color: theme.textMuted }]}>
                Câu rủi ro cao
              </Text>
              <Text style={[styles.readVal, { color: theme.text }]}>
                {formatNumber(scan.readability_report.high_risk_sentence_count)}
              </Text>
            </View>
          </View>
        </Card>
      ) : null}

      {/* Role-Adaptive Panel */}
      {teacherMode ? (
        <Card style={styles.sectionCard}>
          <SectionHeader
            title="Nhận xét & Phê duyệt của Giảng viên"
            subtitle="Đồng bộ trực tiếp vào SQL Server và in kèm Biên bản PDF QR"
          />

          <View style={styles.reviewPillsRow}>
            {REVIEW_OPTIONS.map((opt) => {
              const selected = reviewStatus === opt.value;
              const toneBorder =
                opt.tone === "success"
                  ? theme.successBorder
                  : opt.tone === "warning"
                  ? theme.warningBorder
                  : theme.dangerBorder;
              const toneBg =
                opt.tone === "success"
                  ? theme.successBg
                  : opt.tone === "warning"
                  ? theme.warningBg
                  : theme.dangerBg;
              const toneFg =
                opt.tone === "success"
                  ? theme.success
                  : opt.tone === "warning"
                  ? theme.warning
                  : theme.danger;

              return (
                <Pressable
                  key={opt.value}
                  onPress={() =>
                    setReviewStatus(selected ? "" : opt.value)
                  }
                  style={[
                    styles.reviewPill,
                    {
                      backgroundColor: selected ? toneBg : theme.bgSubtle,
                      borderColor: selected ? toneBorder : theme.border,
                    },
                  ]}
                >
                  <Text
                    style={[
                      styles.reviewPillText,
                      { color: selected ? toneFg : theme.textSub },
                    ]}
                  >
                    {opt.label}
                  </Text>
                </Pressable>
              );
            })}
          </View>

          <TextField
            label="Lời phê / Nhận xét chi tiết"
            multiline
            value={teacherNote}
            onChangeText={(txt) => {
              setTeacherNote(txt);
              if (reviewSuccessMsg) setReviewSuccessMsg(null);
            }}
            placeholder="Nhập nhận xét học thuật hoặc yêu cầu chỉnh sửa cho sinh viên..."
          />

          <View style={styles.templateWrap}>
            <Text style={[styles.templateHeading, { color: theme.textMuted }]}>
              Mẫu nhận xét nhanh
            </Text>
            <View style={styles.templateChips}>
              {teacherTemplates.map((tpl, idx) => (
                <Pressable
                  key={idx}
                  onPress={() =>
                    setTeacherNote((prev) =>
                      prev.trim() ? `${prev.trim()}\n${tpl}` : tpl
                    )
                  }
                  style={[
                    styles.templateChip,
                    { backgroundColor: theme.bgSubtle, borderColor: theme.border },
                  ]}
                >
                  <Text
                    numberOfLines={2}
                    style={[styles.templateText, { color: theme.textSub }]}
                  >
                    + {tpl}
                  </Text>
                </Pressable>
              ))}
            </View>
          </View>

          {reviewErrorMsg ? (
            <View
              style={[
                styles.inlineNotice,
                {
                  backgroundColor: theme.dangerBg,
                  borderColor: theme.dangerBorder,
                },
              ]}
            >
              <ShieldAlert size={16} color={theme.danger} />
              <Text style={[styles.inlineNoticeText, { color: theme.danger }]}>
                {reviewErrorMsg}
              </Text>
            </View>
          ) : null}

          {reviewSuccessMsg ? (
            <View
              style={[
                styles.inlineNotice,
                {
                  backgroundColor: theme.successBg,
                  borderColor: theme.successBorder,
                },
              ]}
            >
              <CheckCircle2 size={16} color={theme.success} />
              <Text style={[styles.inlineNoticeText, { color: theme.success }]}>
                {reviewSuccessMsg}
              </Text>
            </View>
          ) : null}

          <AppButton
            label="Lưu đánh giá"
            loading={saveReviewMutation.isPending}
            icon={<ShieldCheck size={16} color={theme.primaryText} />}
            onPress={() =>
              saveReviewMutation.mutate({
                review_status: reviewStatus,
                teacher_note: teacherNote.trim(),
                class_code: scan.class_code || undefined,
              })
            }
          />
        </Card>
      ) : (
        <>
          {/* Student: Read-only Teacher Feedback */}
          {scan.review_status || scan.teacher_note ? (
            <Card style={styles.sectionCard}>
              <SectionHeader
                title="Nhận xét từ Giảng viên"
                subtitle={
                  scan.reviewed_by
                    ? `${scan.reviewed_by}${
                        scan.reviewed_by_org ? ` (${scan.reviewed_by_org})` : ""
                      }${
                        scan.reviewed_at
                          ? ` • ${formatCompactDate(scan.reviewed_at)}`
                          : ""
                      }`
                    : undefined
                }
              />
              {reviewMeta ? (
                <StatusBadge label={reviewMeta.label} tone={reviewMeta.tone} />
              ) : null}
              {scan.teacher_note ? (
                <View
                  style={[
                    styles.noteReadBox,
                    { backgroundColor: theme.bgSubtle, borderColor: theme.border },
                  ]}
                >
                  <Text style={[styles.noteReadText, { color: theme.text }]}>
                    {scan.teacher_note}
                  </Text>
                </View>
              ) : null}
            </Card>
          ) : null}

          {/* Student Coach: Self-check tips */}
          <Card style={styles.sectionCard}>
            <View style={styles.bannerHead}>
              <Sparkles size={18} color={theme.text} />
              <Text style={[styles.coachTitle, { color: theme.text }]}>
                Gợi ý Tự rà soát (Student Coach)
              </Text>
            </View>
            {scan.self_check_tips && scan.self_check_tips.length > 0 ? (
              <View style={styles.tipsList}>
                {scan.self_check_tips.map((tip, idx) => {
                  const tone = getSeverityColorName(tip.severity);
                  const dotColor =
                    tone === "danger"
                      ? theme.danger
                      : tone === "warning"
                      ? theme.warning
                      : tone === "success"
                      ? theme.success
                      : theme.info;
                  return (
                    <View
                      key={`${tip.category}-${idx}`}
                      style={[
                        styles.tipCard,
                        {
                          backgroundColor: theme.bgSubtle,
                          borderColor: theme.border,
                        },
                      ]}
                    >
                      <View style={styles.tipHeader}>
                        <View
                          style={[styles.tipDot, { backgroundColor: dotColor }]}
                        />
                        <Text style={[styles.tipCategory, { color: theme.text }]}>
                          {stripLeadingSymbols(tip.category)}
                        </Text>
                      </View>
                      <Text style={[styles.tipDetail, { color: theme.textSub }]}>
                        {stripLeadingSymbols(tip.detail)}
                      </Text>
                    </View>
                  );
                })}
              </View>
            ) : (
              <Text style={[styles.emptyTipsText, { color: theme.textSub }]}>
                Không phát hiện điểm bất thường đáng kể. Hãy kiểm tra trích dẫn
                tài liệu tham khảo lần cuối trước khi nộp.
              </Text>
            )}
          </Card>
        </>
      )}

      {/* Sentence-level breakdown */}
      <Card style={styles.sectionCard}>
        <SectionHeader
          title={`Chi tiết từng câu (${formatNumber(sentences.length)})`}
          right={
            sentences.length > 0 ? (
              <View style={styles.sentFilterRow}>
                <Pressable
                  onPress={() => setSentenceFilter("all")}
                  style={[
                    styles.miniFilterBtn,
                    {
                      backgroundColor:
                        sentenceFilter === "all" ? theme.primaryBg : theme.bgSubtle,
                      borderColor:
                        sentenceFilter === "all" ? theme.primaryBg : theme.border,
                    },
                  ]}
                >
                  <Text
                    style={[
                      styles.miniFilterText,
                      {
                        color:
                          sentenceFilter === "all"
                            ? theme.primaryText
                            : theme.textSub,
                      },
                    ]}
                  >
                    Tất cả
                  </Text>
                </Pressable>
                <Pressable
                  onPress={() => setSentenceFilter("flagged")}
                  style={[
                    styles.miniFilterBtn,
                    {
                      backgroundColor:
                        sentenceFilter === "flagged"
                          ? theme.primaryBg
                          : theme.bgSubtle,
                      borderColor:
                        sentenceFilter === "flagged"
                          ? theme.primaryBg
                          : theme.border,
                    },
                  ]}
                >
                  <Text
                    style={[
                      styles.miniFilterText,
                      {
                        color:
                          sentenceFilter === "flagged"
                            ? theme.primaryText
                            : theme.textSub,
                      },
                    ]}
                  >
                    Cần lưu ý
                  </Text>
                </Pressable>
              </View>
            ) : undefined
          }
        />

        {filteredSentences.length === 0 ? (
          <View style={styles.emptySentBox}>
            <FileText size={18} color={theme.textMuted} />
            <Text style={[styles.emptyTipsText, { color: theme.textSub }]}>
              {sentences.length === 0
                ? "Lượt quét này chưa lưu dữ liệu bóc tách cấp độ câu."
                : "Không có câu nào nằm trong nhóm nghi vấn AI."}
            </Text>
          </View>
        ) : (
          <View style={styles.sentList}>
            {filteredSentences.map((s, idx) => {
              const sTone: SemanticTone =
                s.highlight_color === "red"
                  ? "danger"
                  : s.highlight_color === "yellow"
                  ? "warning"
                  : "success";
              const accent =
                sTone === "danger"
                  ? theme.danger
                  : sTone === "warning"
                  ? theme.warning
                  : theme.success;
              const sentNum = s.sentence_index ?? idx + 1;

              return (
                <View
                  key={`${sentNum}-${idx}`}
                  style={[
                    styles.sentItem,
                    {
                      backgroundColor: theme.bgSubtle,
                      borderColor: theme.border,
                      borderLeftColor: accent,
                    },
                  ]}
                >
                  <View style={styles.sentTop}>
                    <Text style={[styles.sentIndex, { color: theme.textMuted }]}>
                      Câu #{sentNum}
                    </Text>
                    <StatusBadge
                      label={
                        s.ai_percentage || formatPercent(s.ai_probability, 1)
                      }
                      tone={sTone}
                    />
                  </View>
                  <Text style={[styles.sentText, { color: theme.text }]}>
                    {s.sentence}
                  </Text>
                </View>
              );
            })}
          </View>
        )}
      </Card>
    </ScreenContainer>
  );
}

const styles = StyleSheet.create({
  flex1: { flex: 1 },
  topBar: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  },
  backBtn: {
    width: 40,
    height: 40,
    borderRadius: RADIUS.md,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  topTitle: {
    fontSize: 17,
    fontWeight: "700",
    letterSpacing: -0.2,
  },
  stateCard: {
    alignItems: "center",
    paddingVertical: 28,
    paddingHorizontal: 20,
    gap: 10,
  },
  iconBox: {
    width: 48,
    height: 48,
    borderRadius: 14,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  stateTitle: {
    fontSize: 16,
    fontWeight: "700",
    textAlign: "center",
  },
  stateDesc: {
    fontSize: 13.5,
    lineHeight: 20,
    textAlign: "center",
  },
  stateBtn: {
    marginTop: 6,
    width: "100%",
  },
  heroCard: {
    gap: 12,
  },
  heroTopRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 14,
  },
  gaugeBox: {
    alignItems: "center",
    justifyContent: "center",
  },
  gaugeCenter: {
    position: "absolute",
    alignItems: "center",
    justifyContent: "center",
  },
  gaugePct: {
    fontSize: 19,
    fontWeight: "800",
    fontVariant: ["tabular-nums"],
  },
  gaugeLabel: {
    fontSize: 11,
    fontWeight: "600",
  },
  heroMainInfo: {
    flex: 1,
    gap: 6,
  },
  docTitle: {
    fontSize: 16,
    fontWeight: "700",
    lineHeight: 22,
  },
  badgeWrap: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
  },
  tierText: {
    fontSize: 12.5,
    fontWeight: "500",
  },
  metaGrid: {
    gap: 8,
  },
  metaRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 10,
  },
  metaKey: {
    fontSize: 12.5,
    fontWeight: "500",
  },
  metaVal: {
    fontSize: 12.5,
    fontWeight: "600",
    textAlign: "right",
    flexShrink: 1,
  },
  auditCodeBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  auditCodeText: {
    fontSize: 12.5,
    fontWeight: "700",
    fontVariant: ["tabular-nums"],
  },
  heroBtnCol: {
    gap: 8,
    marginTop: 4,
  },
  inlineNotice: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    borderWidth: 1,
    borderRadius: RADIUS.md,
    paddingHorizontal: 12,
    paddingVertical: 10,
  },
  inlineNoticeText: {
    flex: 1,
    fontSize: 13,
    lineHeight: 18,
    fontWeight: "500",
  },
  bannerHead: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  bannerTitle: {
    fontSize: 14.5,
    fontWeight: "700",
  },
  bannerBody: {
    fontSize: 13.5,
    lineHeight: 19,
  },
  sectionCard: {
    gap: 12,
  },
  xaiGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
  },
  xaiTile: {
    width: "48.5%",
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 12,
    gap: 4,
  },
  xaiLabel: {
    fontSize: 11.5,
    fontWeight: "600",
  },
  xaiNum: {
    fontSize: 18,
    fontWeight: "700",
    fontVariant: ["tabular-nums"],
  },
  xaiSub: {
    fontSize: 11.5,
  },
  clicheWrap: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
  },
  clichePill: {
    borderWidth: 1,
    borderRadius: RADIUS.full,
    paddingHorizontal: 10,
    paddingVertical: 4,
  },
  clicheText: {
    fontSize: 12,
    fontWeight: "600",
  },
  bulletList: {
    gap: 6,
  },
  bulletRow: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 8,
  },
  bulletDot: {
    width: 5,
    height: 5,
    borderRadius: 3,
    marginTop: 7,
  },
  bulletText: {
    flex: 1,
    fontSize: 13,
    lineHeight: 19,
  },
  sectionList: {
    gap: 8,
  },
  secItem: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 12,
    gap: 8,
  },
  secTop: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
  },
  secHeading: {
    flex: 1,
    fontSize: 13.5,
    fontWeight: "700",
  },
  progressTrack: {
    height: 6,
    borderRadius: 99,
    overflow: "hidden",
  },
  progressFill: {
    height: "100%",
    borderRadius: 99,
  },
  secMeta: {
    fontSize: 12,
  },
  readGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
  },
  readItem: {
    width: "48.5%",
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 10,
    gap: 3,
  },
  readVal: {
    fontSize: 15,
    fontWeight: "700",
  },
  reviewPillsRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
  },
  reviewPill: {
    borderWidth: 1,
    borderRadius: RADIUS.full,
    paddingHorizontal: 12,
    paddingVertical: 8,
  },
  reviewPillText: {
    fontSize: 12.5,
    fontWeight: "600",
  },
  templateWrap: {
    gap: 6,
  },
  templateHeading: {
    fontSize: 12,
    fontWeight: "600",
  },
  templateChips: {
    gap: 6,
  },
  templateChip: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    paddingHorizontal: 10,
    paddingVertical: 8,
  },
  templateText: {
    fontSize: 12.5,
    lineHeight: 17,
  },
  noteReadBox: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 12,
  },
  noteReadText: {
    fontSize: 13.5,
    lineHeight: 20,
  },
  coachTitle: {
    fontSize: 16,
    fontWeight: "700",
  },
  tipsList: {
    gap: 8,
  },
  tipCard: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 12,
    gap: 4,
  },
  tipHeader: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  tipDot: {
    width: 8,
    height: 8,
    borderRadius: 4,
  },
  tipCategory: {
    fontSize: 13.5,
    fontWeight: "700",
  },
  tipDetail: {
    fontSize: 13,
    lineHeight: 19,
  },
  emptyTipsText: {
    fontSize: 13,
    lineHeight: 19,
  },
  sentFilterRow: {
    flexDirection: "row",
    gap: 6,
  },
  miniFilterBtn: {
    borderWidth: 1,
    borderRadius: RADIUS.full,
    paddingHorizontal: 10,
    paddingVertical: 5,
  },
  miniFilterText: {
    fontSize: 11.5,
    fontWeight: "600",
  },
  emptySentBox: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    paddingVertical: 8,
  },
  sentList: {
    gap: 8,
  },
  sentItem: {
    borderWidth: 1,
    borderLeftWidth: 4,
    borderRadius: RADIUS.md,
    padding: 12,
    gap: 6,
  },
  sentTop: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  sentIndex: {
    fontSize: 12,
    fontWeight: "700",
  },
  sentText: {
    fontSize: 13.5,
    lineHeight: 20,
  },
});
