import React, { useCallback, useMemo, useState } from "react";
import {
  Pressable,
  RefreshControl,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { router, useLocalSearchParams, type Href } from "expo-router";
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  ArrowLeft,
  ChevronRight,
  GitCompareArrows,
  Info,
  Lock,
  ShieldAlert,
  Users,
} from "lucide-react-native";
import { fetchClassroomBatchDetailApi } from "../../src/api/classroom";
import type { ClassroomSubmission } from "../../src/api/types";
import {
  AppButton,
  Card,
  Divider,
  EmptyState,
  ErrorState,
  LoadingBlock,
  ScreenContainer,
  SectionHeader,
  StatusBadge,
} from "../../src/components/ui/Primitives";
import { isTeacherUser, useAuthStore } from "../../src/stores/authStore";
import { RADIUS, SPACING, useAppTheme } from "../../src/theme/theme";
import {
  formatCompactDate,
  formatNumber,
  formatPercent,
  getAuthorshipTierLabel,
  getRiskMeta,
  stripLeadingSymbols,
} from "../../src/utils/formatters";

type RiskFilter = "all" | "high" | "moderate" | "bypass" | "safe";

const RISK_FILTERS: { id: RiskFilter; label: string }[] = [
  { id: "all", label: "Tất cả" },
  { id: "high", label: "Nguy cơ cao" },
  { id: "moderate", label: "Cần xem xét" },
  { id: "bypass", label: "Bypass" },
  { id: "safe", label: "An toàn" },
];

export default function ClassroomBatchDetailScreen() {
  const theme = useAppTheme();
  const { id } = useLocalSearchParams<{ id: string }>();
  const batchId = useMemo(() => {
    const n = Number(id);
    return Number.isInteger(n) && n > 0 ? n : 0;
  }, [id]);

  const user = useAuthStore((s) => s.user);
  const token = useAuthStore((s) => s.token);
  const isAuthenticated = Boolean(user && token);
  const teacherAllowed = Boolean(isAuthenticated && isTeacherUser(user));

  const [riskFilter, setRiskFilter] = useState<RiskFilter>("all");

  const batchQuery = useQuery({
    queryKey: ["classroom-batch", batchId],
    queryFn: () => fetchClassroomBatchDetailApi(batchId),
    enabled: teacherAllowed && batchId > 0,
  });

  const handleBack = useCallback(() => {
    if (router.canGoBack()) {
      router.back();
    } else {
      router.replace("/(tabs)" as Href);
    }
  }, []);

  const renderTopBar = () => (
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
          Đợt chấm lớp #{id || "--"}
        </Text>
        <Text style={[styles.topSub, { color: theme.textSub }]}>
          Xếp hạng rủi ro & Đối chiếu trùng lặp chéo nội bộ
        </Text>
      </View>
    </View>
  );

  // RBAC GUARD: Chặn Khách & Sinh viên trước khi gọi API (0 HTTP 401/403)
  if (!teacherAllowed) {
    return (
      <ScreenContainer>
        {renderTopBar()}
        <Card style={styles.lockCard}>
          <View
            style={[
              styles.lockIconBox,
              { backgroundColor: theme.warningBg, borderColor: theme.warningBorder },
            ]}
          >
            <Lock size={24} color={theme.warning} />
          </View>
          <Text style={[styles.lockTitle, { color: theme.text }]}>
            Quyền truy cập Giảng viên (RBAC)
          </Text>
          <Text style={[styles.lockDesc, { color: theme.textSub }]}>
            {isAuthenticated
              ? "Tài khoản Sinh viên không có quyền xem danh sách chấm bài tập thể của cả lớp học phần."
              : "Vui lòng đăng nhập bằng tài khoản Giảng viên để xem báo cáo chấm lớp .ZIP và cảnh báo trùng lặp chéo."}
          </Text>
          <View style={styles.lockActions}>
            {!isAuthenticated ? (
              <AppButton
                label="Đăng nhập Giảng viên"
                onPress={() => router.push("/auth" as Href)}
              />
            ) : null}
            <AppButton
              label="Quay lại"
              variant="outline"
              onPress={handleBack}
            />
          </View>
        </Card>
      </ScreenContainer>
    );
  }

  if (batchId <= 0) {
    return (
      <ScreenContainer>
        {renderTopBar()}
        <ErrorState
          title="Mã đợt chấm không hợp lệ"
          message="Không xác định được ID đợt chấm lớp cần mở."
          onRetry={handleBack}
        />
      </ScreenContainer>
    );
  }

  if (batchQuery.isLoading && !batchQuery.data) {
    return (
      <ScreenContainer>
        {renderTopBar()}
        <LoadingBlock message="Đang tải báo cáo đợt chấm lớp học..." />
      </ScreenContainer>
    );
  }

  if (batchQuery.isError || !batchQuery.data) {
    const errMsg =
      batchQuery.error instanceof Error
        ? batchQuery.error.message
        : "Không thể tải chi tiết đợt chấm lớp.";
    return (
      <ScreenContainer>
        {renderTopBar()}
        <ErrorState message={errMsg} onRetry={() => batchQuery.refetch()} />
      </ScreenContainer>
    );
  }

  const batch = batchQuery.data;
  const submissions = batch.submissions ?? [];
  const simPairs = batch.similarity_pairs ?? [];

  const filteredSubmissions = submissions.filter((sub: ClassroomSubmission) => {
    switch (riskFilter) {
      case "high":
        return sub.risk_level === "high";
      case "moderate":
        return sub.risk_level === "moderate";
      case "bypass":
        return sub.has_bypass_warning;
      case "safe":
        return sub.risk_level === "safe";
      default:
        return true;
    }
  });

  const avgTone =
    batch.avg_ai_probability >= 0.7
      ? "danger"
      : batch.avg_ai_probability >= 0.45
      ? "warning"
      : "success";

  return (
    <ScreenContainer
      refreshControl={
        <RefreshControl
          refreshing={batchQuery.isRefetching}
          onRefresh={() => {
            void batchQuery.refetch();
          }}
          tintColor={theme.text}
          colors={[theme.text]}
        />
      }
    >
      {renderTopBar()}

      {/* Batch Header Card */}
      <Card style={styles.headerCard}>
        <View style={styles.headerTop}>
          <View style={styles.flex1}>
            <Text style={[styles.batchName, { color: theme.text }]}>
              {stripLeadingSymbols(batch.batch_name)}
            </Text>
            <Text style={[styles.batchMeta, { color: theme.textSub }]}>
              {batch.teacher_name || "Giảng viên"} |{" "}
              {formatCompactDate(batch.created_at)}
            </Text>
          </View>
          <StatusBadge
            label={`TB AI ${formatPercent(batch.avg_ai_probability, 1)}`}
            tone={avgTone}
          />
        </View>

        {batch.class_code ? (
          <View style={styles.classCodeRow}>
            <View
              style={[
                styles.classPill,
                { backgroundColor: theme.bgSubtle, borderColor: theme.border },
              ]}
            >
              <Text style={[styles.classPillText, { color: theme.text }]}>
                Lớp học phần: {batch.class_code}
              </Text>
            </View>
          </View>
        ) : null}

        <Divider />

        {/* 6 Compact KPI Boxes (2 rows x 3 cols) */}
        <View style={styles.kpiGrid}>
          <View
            style={[
              styles.kpiCell,
              { backgroundColor: theme.bgSubtle, borderColor: theme.border },
            ]}
          >
            <Text style={[styles.kpiValue, { color: theme.text }]}>
              {formatNumber(batch.total_files)}
            </Text>
            <Text style={[styles.kpiLabel, { color: theme.textSub }]}>
              Tổng bài
            </Text>
          </View>

          <View
            style={[
              styles.kpiCell,
              { backgroundColor: theme.dangerBg, borderColor: theme.dangerBorder },
            ]}
          >
            <Text style={[styles.kpiValue, { color: theme.danger }]}>
              {formatNumber(batch.high_risk_count)}
            </Text>
            <Text style={[styles.kpiLabel, { color: theme.textSub }]}>
              Nguy cơ cao
            </Text>
          </View>

          <View
            style={[
              styles.kpiCell,
              { backgroundColor: theme.warningBg, borderColor: theme.warningBorder },
            ]}
          >
            <Text style={[styles.kpiValue, { color: theme.warning }]}>
              {formatNumber(batch.moderate_risk_count)}
            </Text>
            <Text style={[styles.kpiLabel, { color: theme.textSub }]}>
              Cần xem xét
            </Text>
          </View>

          <View
            style={[
              styles.kpiCell,
              { backgroundColor: theme.successBg, borderColor: theme.successBorder },
            ]}
          >
            <Text style={[styles.kpiValue, { color: theme.success }]}>
              {formatNumber(batch.safe_count)}
            </Text>
            <Text style={[styles.kpiLabel, { color: theme.textSub }]}>
              An toàn
            </Text>
          </View>

          <View
            style={[
              styles.kpiCell,
              {
                backgroundColor:
                  batch.bypass_count > 0 ? theme.dangerBg : theme.bgSubtle,
                borderColor:
                  batch.bypass_count > 0 ? theme.dangerBorder : theme.border,
              },
            ]}
          >
            <Text
              style={[
                styles.kpiValue,
                {
                  color: batch.bypass_count > 0 ? theme.danger : theme.text,
                },
              ]}
            >
              {formatNumber(batch.bypass_count)}
            </Text>
            <Text style={[styles.kpiLabel, { color: theme.textSub }]}>
              Bypass
            </Text>
          </View>

          <View
            style={[
              styles.kpiCell,
              {
                backgroundColor:
                  simPairs.length > 0 ? theme.warningBg : theme.bgSubtle,
                borderColor:
                  simPairs.length > 0 ? theme.warningBorder : theme.border,
              },
            ]}
          >
            <Text
              style={[
                styles.kpiValue,
                {
                  color: simPairs.length > 0 ? theme.warning : theme.text,
                },
              ]}
            >
              {formatNumber(simPairs.length)}
            </Text>
            <Text style={[styles.kpiLabel, { color: theme.textSub }]}>
              Trùng lặp chéo
            </Text>
          </View>
        </View>
      </Card>

      {/* Lưu ý học thuật cho kết quả chấm lớp */}
      <View
        style={[
          styles.disclaimerBox,
          {
            backgroundColor: theme.warningBg,
            borderColor: theme.warningBorder,
          },
        ]}
      >
        <Info size={16} color={theme.warning} style={styles.disclaimerIcon} />
        <View style={styles.flex1}>
          <Text style={[styles.disclaimerTitle, { color: theme.warning }]}>
            Lưu ý học thuật — Kết quả chấm lớp chỉ mang tính tham khảo
          </Text>
          <Text style={[styles.disclaimerBody, { color: theme.textSub }]}>
            Bảng xếp hạng rủi ro AI chỉ hỗ trợ giảng viên sàng lọc ban đầu,
            không nên dựa vào chỉ số này để đánh giá toàn bộ bài của sinh viên;
            hãy kiểm tra chi tiết từng câu và trao đổi trực tiếp khi cần.
          </Text>
        </View>
      </View>

      {/* Cross-Student Similarity Warning (>= 75%) */}
      {simPairs.length > 0 ? (
        <Card
          style={{
            backgroundColor: theme.warningBg,
            borderColor: theme.warningBorder,
            gap: 12,
          }}
        >
          <View style={styles.simHeader}>
            <AlertTriangle size={19} color={theme.warning} />
            <View style={styles.flex1}>
              <Text style={[styles.simTitle, { color: theme.text }]}>
                Cảnh báo Trùng lặp Chéo nội bộ lớp (&gt;= 75%)
              </Text>
              <Text style={[styles.simSubtitle, { color: theme.textSub }]}>
                Phát hiện {formatNumber(simPairs.length)} cặp bài có độ tương đồng
                TF-IDF Cosine cao bất thường
              </Text>
            </View>
          </View>

          <View style={styles.simList}>
            {simPairs.map((pair, idx) => {
              const canCompare =
                typeof pair.scan_id_a === "number" &&
                pair.scan_id_a > 0 &&
                typeof pair.scan_id_b === "number" &&
                pair.scan_id_b > 0;
              return (
                <View
                  key={`${pair.scan_id_a}-${pair.scan_id_b}-${idx}`}
                  style={[
                    styles.simItem,
                    { backgroundColor: theme.card, borderColor: theme.border },
                  ]}
                >
                  <View style={styles.simItemTop}>
                    <View style={styles.simNamesWrap}>
                      <Users size={15} color={theme.textSub} />
                      <Text
                        numberOfLines={2}
                        style={[styles.simPairTitle, { color: theme.text }]}
                      >
                        {pair.student_a} vs {pair.student_b}
                      </Text>
                    </View>
                    <StatusBadge
                      label={`${Number(pair.similarity_pct || 0).toFixed(1)}%`}
                      tone={pair.level === "critical" ? "danger" : "warning"}
                    />
                  </View>

                  <Text style={[styles.simFiles, { color: theme.textMuted }]}>
                    {pair.title_a} / {pair.title_b} |{" "}
                    {formatNumber(pair.shared_word_count)} từ chung
                  </Text>

                  <Text style={[styles.simReason, { color: theme.textSub }]}>
                    {pair.reason}
                  </Text>

                  <AppButton
                    label="So sánh cặp bài"
                    variant="outline"
                    compact
                    disabled={!canCompare}
                    icon={<GitCompareArrows size={15} color={theme.text} />}
                    onPress={() => {
                      if (!canCompare) return;
                      router.push({
                        pathname: "/compare",
                        params: {
                          oldId: String(pair.scan_id_a),
                          newId: String(pair.scan_id_b),
                        },
                      } as Href);
                    }}
                  />
                </View>
              );
            })}
          </View>
        </Card>
      ) : null}

      {/* Risk Filter Pills & Ranked Submissions */}
      <View style={styles.rankSection}>
        <SectionHeader
          title={`Bảng xếp hạng bài nộp (${formatNumber(filteredSubmissions.length)})`}
          subtitle="Sắp xếp theo mức độ cảnh báo Anti-Bypass & xác suất AI giảm dần"
        />

        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={styles.filterScroll}
        >
          {RISK_FILTERS.map((f) => {
            const active = f.id === riskFilter;
            return (
              <Pressable
                key={f.id}
                onPress={() => setRiskFilter(f.id)}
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
                  {f.label}
                </Text>
              </Pressable>
            );
          })}
        </ScrollView>

        {filteredSubmissions.length === 0 ? (
          <EmptyState
            title="Không có bài nộp thuộc nhóm lọc này"
            description="Thử chọn bộ lọc Tất cả để xem toàn bộ bài trong đợt chấm."
            actionLabel="Xem tất cả"
            onAction={() => setRiskFilter("all")}
          />
        ) : (
          <View style={styles.subList}>
            {filteredSubmissions.map((sub, idx) => {
              const riskMeta = getRiskMeta(sub.risk_level);
              return (
                <Pressable
                  key={sub.scan_id}
                  onPress={() =>
                    router.push({
                      pathname: "/scan/[id]",
                      params: { id: String(sub.scan_id) },
                    } as Href)
                  }
                  style={({ pressed }) => [
                    styles.subCard,
                    {
                      backgroundColor: theme.card,
                      borderColor: theme.border,
                      opacity: pressed ? 0.88 : 1,
                    },
                  ]}
                >
                  <View style={styles.subTopRow}>
                    <View
                      style={[
                        styles.rankBadge,
                        { backgroundColor: theme.bgSubtle, borderColor: theme.border },
                      ]}
                    >
                      <Text style={[styles.rankNum, { color: theme.text }]}>
                        #{idx + 1}
                      </Text>
                    </View>

                    <View style={styles.flex1}>
                      <Text
                        numberOfLines={1}
                        style={[styles.subStudent, { color: theme.text }]}
                      >
                        {sub.student_label || sub.title}
                      </Text>
                      <Text
                        numberOfLines={1}
                        style={[styles.subFile, { color: theme.textMuted }]}
                      >
                        {sub.title}
                      </Text>
                    </View>

                    <ChevronRight size={17} color={theme.textMuted} />
                  </View>

                  <View style={styles.subBadges}>
                    <StatusBadge
                      label={`AI ${formatPercent(sub.ai_probability, 1)}`}
                      tone={riskMeta.tone}
                    />
                    <StatusBadge label={riskMeta.label} tone={riskMeta.tone} />
                    {sub.has_bypass_warning ? (
                      <View
                        style={[
                          styles.bypassPill,
                          {
                            backgroundColor: theme.dangerBg,
                            borderColor: theme.dangerBorder,
                          },
                        ]}
                      >
                        <ShieldAlert size={12} color={theme.danger} />
                        <Text style={[styles.bypassText, { color: theme.danger }]}>
                          Anti-Bypass
                        </Text>
                      </View>
                    ) : null}
                  </View>

                  <Text style={[styles.subMetaLine, { color: theme.textSub }]}>
                    {sub.language.toUpperCase()} |{" "}
                    {formatNumber(sub.word_count)} từ |{" "}
                    {getAuthorshipTierLabel(sub.authorship_tier)}
                  </Text>
                </Pressable>
              );
            })}
          </View>
        )}
      </View>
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
    fontSize: 18,
    fontWeight: "700",
    letterSpacing: -0.2,
  },
  topSub: {
    fontSize: 12,
    marginTop: 1,
  },
  lockCard: {
    alignItems: "center",
    paddingVertical: 28,
    paddingHorizontal: 20,
    gap: 12,
  },
  lockIconBox: {
    width: 52,
    height: 52,
    borderRadius: 14,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  lockTitle: {
    fontSize: 17,
    fontWeight: "700",
    textAlign: "center",
  },
  lockDesc: {
    fontSize: 13.5,
    lineHeight: 20,
    textAlign: "center",
  },
  lockActions: {
    width: "100%",
    gap: 10,
    marginTop: 4,
  },
  headerCard: {
    gap: 10,
  },
  headerTop: {
    flexDirection: "row",
    alignItems: "flex-start",
    justifyContent: "space-between",
    gap: 10,
  },
  batchName: {
    fontSize: 17,
    fontWeight: "700",
    lineHeight: 23,
  },
  batchMeta: {
    fontSize: 12.5,
    marginTop: 3,
  },
  classCodeRow: {
    flexDirection: "row",
  },
  classPill: {
    borderWidth: 1,
    borderRadius: RADIUS.full,
    paddingHorizontal: 10,
    paddingVertical: 4,
  },
  classPillText: {
    fontSize: 12,
    fontWeight: "600",
  },
  kpiGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
  },
  kpiCell: {
    width: "31.5%",
    borderWidth: 1,
    borderRadius: RADIUS.md,
    paddingVertical: 10,
    paddingHorizontal: 8,
    alignItems: "center",
    gap: 2,
  },
  kpiValue: {
    fontSize: 18,
    fontWeight: "800",
    fontVariant: ["tabular-nums"],
  },
  kpiLabel: {
    fontSize: 11,
    fontWeight: "600",
    textAlign: "center",
  },
  simHeader: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 10,
  },
  simTitle: {
    fontSize: 15,
    fontWeight: "700",
  },
  simSubtitle: {
    fontSize: 12.5,
    lineHeight: 18,
    marginTop: 2,
  },
  simList: {
    gap: 10,
  },
  simItem: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 12,
    gap: 8,
  },
  simItemTop: {
    flexDirection: "row",
    alignItems: "flex-start",
    justifyContent: "space-between",
    gap: 8,
  },
  simNamesWrap: {
    flex: 1,
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  simPairTitle: {
    flex: 1,
    fontSize: 14,
    fontWeight: "700",
  },
  simFiles: {
    fontSize: 12,
  },
  simReason: {
    fontSize: 13,
    lineHeight: 18,
  },
  rankSection: {
    gap: 10,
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
  subList: {
    gap: 10,
  },
  subCard: {
    borderWidth: 1,
    borderRadius: RADIUS.lg,
    padding: SPACING.md,
    gap: 8,
  },
  subTopRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  },
  rankBadge: {
    width: 34,
    height: 34,
    borderRadius: RADIUS.sm,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  rankNum: {
    fontSize: 12.5,
    fontWeight: "700",
    fontVariant: ["tabular-nums"],
  },
  subStudent: {
    fontSize: 14.5,
    fontWeight: "700",
  },
  subFile: {
    fontSize: 12,
    marginTop: 1,
  },
  subBadges: {
    flexDirection: "row",
    flexWrap: "wrap",
    alignItems: "center",
    gap: 6,
  },
  bypassPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 4,
    borderWidth: 1,
    borderRadius: RADIUS.full,
    paddingHorizontal: 9,
    paddingVertical: 4,
  },
  bypassText: {
    fontSize: 12,
    fontWeight: "600",
  },
  subMetaLine: {
    fontSize: 12,
    fontWeight: "500",
  },
  disclaimerBox: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 10,
    borderWidth: 1,
    borderRadius: RADIUS.md,
    paddingHorizontal: 12,
    paddingVertical: 10,
  },
  disclaimerIcon: {
    marginTop: 2,
  },
  disclaimerTitle: {
    fontSize: 13,
    fontWeight: "700",
    marginBottom: 2,
  },
  disclaimerBody: {
    fontSize: 12.2,
    lineHeight: 18,
  },
});
