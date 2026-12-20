import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  FlatList,
  KeyboardAvoidingView,
  Modal,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { router, useLocalSearchParams, type Href } from "expo-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowLeftRight,
  ArrowRight,
  Check,
  ChevronDown,
  GitCompareArrows,
  KeyRound,
  Search,
  X,
} from "lucide-react-native";
import { compareVersionsApi, fetchHistoryApi } from "../src/api/history";
import type {
  CompareResponse,
  HistoryListItem,
  VersionDiffItem,
} from "../src/api/types";
import {
  AppButton,
  Card,
  Divider,
  EmptyState,
  ErrorState,
  LoadingBlock,
  ScreenContainer,
  SectionHeader,
  SegmentedControl,
  StatusBadge,
  TextField,
} from "../src/components/ui/Primitives";
import { useAuthStore } from "../src/stores/authStore";
import { RADIUS, SPACING, useAppTheme } from "../src/theme/theme";
import {
  countWords,
  formatCompactDate,
  formatNumber,
  formatPercent,
  stripLeadingSymbols,
  type SemanticTone,
} from "../src/utils/formatters";

type CompareMode = "history" | "text";
type PickerTarget = "old" | "new" | null;

function getDiffStatusMeta(status: string): {
  label: string;
  tone: SemanticTone;
} {
  switch (status) {
    case "improved":
      return { label: "Đã cải thiện", tone: "success" };
    case "modified_safe":
      return { label: "Sửa an toàn", tone: "success" };
    case "unchanged_safe":
      return { label: "Giữ nguyên tự nhiên", tone: "neutral" };
    case "added_safe":
      return { label: "Mới thêm (an toàn)", tone: "info" };
    case "unchanged_risk":
      return { label: "Giữ nguyên (rủi ro)", tone: "warning" };
    case "still_risk":
    case "worsened":
      return { label: "Còn dấu hiệu AI", tone: "danger" };
    case "added_risk":
      return { label: "Mới thêm (nghi AI)", tone: "danger" };
    case "removed":
      return { label: "Đã lược bỏ", tone: "neutral" };
    default:
      return { label: status || "Khác", tone: "neutral" };
  }
}

function getSummaryTone(tone: string): SemanticTone {
  if (tone === "improved") return "success";
  if (tone === "worse") return "danger";
  return "neutral";
}

export default function CompareVersionsScreen() {
  const theme = useAppTheme();
  const params = useLocalSearchParams<{ oldId?: string; newId?: string }>();

  const initialOldId = useMemo(() => {
    const n = Number(params.oldId);
    return Number.isInteger(n) && n > 0 ? n : null;
  }, [params.oldId]);

  const initialNewId = useMemo(() => {
    const n = Number(params.newId);
    return Number.isInteger(n) && n > 0 ? n : null;
  }, [params.newId]);

  const user = useAuthStore((s) => s.user);
  const token = useAuthStore((s) => s.token);
  const isAuthenticated = Boolean(user && token);

  const [mode, setMode] = useState<CompareMode>("history");
  const [oldScanId, setOldScanId] = useState<number | null>(initialOldId);
  const [newScanId, setNewScanId] = useState<number | null>(initialNewId);
  const [oldText, setOldText] = useState("");
  const [newText, setNewText] = useState("");
  const [validationError, setValidationError] = useState<string | null>(null);
  const [pickerTarget, setPickerTarget] = useState<PickerTarget>(null);
  const [modalSearch, setModalSearch] = useState("");
  const [diffFilter, setDiffFilter] = useState<"all" | "changed">("all");
  const [result, setResult] = useState<CompareResponse | null>(null);

  useEffect(() => {
    if (initialOldId) {
      setMode("history");
      setOldScanId(initialOldId);
    }
    if (initialNewId) {
      setMode("history");
      setNewScanId(initialNewId);
    }
  }, [initialOldId, initialNewId]);

  const historyQuery = useQuery({
    queryKey: ["history-compare-list", user?.id],
    queryFn: () => fetchHistoryApi({ limit: 40 }),
    enabled: isAuthenticated,
  });

  const compareMutation = useMutation({
    mutationFn: compareVersionsApi,
    onSuccess: (data) => {
      setResult(data);
      setValidationError(null);
    },
    onError: (err: unknown) => {
      const msg =
        err instanceof Error
          ? err.message
          : "Không thể thực hiện so sánh 2 phiên bản.";
      setValidationError(msg);
    },
  });

  // Nếu được điều hướng từ Cảnh báo Trùng lặp Chéo lớp (đủ cả oldId & newId), tự động chạy đối chiếu 1 lần
  const autoTriggeredKeyRef = useRef<string | null>(null);
  useEffect(() => {
    if (
      isAuthenticated &&
      initialOldId &&
      initialNewId &&
      autoTriggeredKeyRef.current !== `${initialOldId}-${initialNewId}`
    ) {
      autoTriggeredKeyRef.current = `${initialOldId}-${initialNewId}`;
      compareMutation.mutate({
        old_scan_id: initialOldId,
        new_scan_id: initialNewId,
        threshold: 0.5,
      });
    }
  }, [compareMutation, initialNewId, initialOldId, isAuthenticated]);

  const historyItems = historyQuery.data?.history ?? [];

  const historyById = useMemo(() => {
    const map = new Map<number, HistoryListItem>();
    for (const it of historyItems) {
      map.set(it.id, it);
    }
    return map;
  }, [historyItems]);

  const filteredModalItems = useMemo(() => {
    const q = modalSearch.trim().toLowerCase();
    if (!q) return historyItems;
    return historyItems.filter(
      (it) =>
        (it.title || "").toLowerCase().includes(q) ||
        (it.author_name || "").toLowerCase().includes(q) ||
        String(it.id).includes(q)
    );
  }, [historyItems, modalSearch]);

  const handleBack = useCallback(() => {
    if (router.canGoBack()) {
      router.back();
    } else {
      router.replace("/(tabs)/history" as Href);
    }
  }, []);

  const handleSwap = useCallback(() => {
    setValidationError(null);
    if (mode === "history") {
      setOldScanId(newScanId);
      setNewScanId(oldScanId);
    } else {
      setOldText(newText);
      setNewText(oldText);
    }
  }, [mode, newScanId, newText, oldScanId, oldText]);

  const handleRunCompare = useCallback(() => {
    setValidationError(null);
    if (mode === "history") {
      if (!oldScanId || !newScanId) {
        setValidationError(
          "Vui lòng chọn đầy đủ cả Bản cũ và Bản mới từ Lịch sử."
        );
        return;
      }
      compareMutation.mutate({
        old_scan_id: oldScanId,
        new_scan_id: newScanId,
        threshold: 0.5,
      });
      return;
    }

    const cleanOld = oldText.trim();
    const cleanNew = newText.trim();
    if (cleanOld.length < 10 || cleanNew.length < 10) {
      setValidationError(
        "Cả Bản nháp cũ và Bản chỉnh sửa mới đều cần ít nhất 10 ký tự."
      );
      return;
    }
    compareMutation.mutate({
      old_text: cleanOld,
      new_text: cleanNew,
      threshold: 0.5,
    });
  }, [compareMutation, mode, newScanId, newText, oldScanId, oldText]);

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
        <Text style={[styles.topTitle, { color: theme.text }]}>
          So sánh 2 phiên bản
        </Text>
        <Text style={[styles.topSub, { color: theme.textSub }]}>
          Version Diff & AI Reduction Tracker
        </Text>
      </View>
    </View>
  );

  // OPTION 2 GUEST GATE
  if (!isAuthenticated) {
    return (
      <ScreenContainer>
        {renderTopBar()}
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
            Đăng nhập để so sánh phiên bản
          </Text>
          <Text style={[styles.stateDesc, { color: theme.textSub }]}>
            Tính năng đối chiếu từng câu giữa Bản cũ và Bản mới yêu cầu đăng
            nhập để truy xuất dữ liệu lịch sử hoặc chạy mô hình AI từ máy chủ.
          </Text>
          <AppButton
            label="Đăng nhập / Đăng ký"
            onPress={() => router.push("/auth" as Href)}
            style={styles.stateBtn}
          />
        </Card>
      </ScreenContainer>
    );
  }

  const renderSelectorBox = (
    label: string,
    selectedId: number | null,
    target: "old" | "new"
  ) => {
    const matched = selectedId ? historyById.get(selectedId) : undefined;
    return (
      <Pressable
        onPress={() => {
          setModalSearch("");
          setPickerTarget(target);
        }}
        style={({ pressed }) => [
          styles.selectorBox,
          {
            backgroundColor: theme.bgSubtle,
            borderColor: selectedId ? theme.borderStrong : theme.border,
            opacity: pressed ? 0.85 : 1,
          },
        ]}
      >
        <View style={styles.flex1}>
          <Text style={[styles.selectorLabel, { color: theme.textMuted }]}>
            {label}
          </Text>
          {matched ? (
            <>
              <Text
                numberOfLines={1}
                style={[styles.selectorTitle, { color: theme.text }]}
              >
                #{matched.id} — {stripLeadingSymbols(matched.title)}
              </Text>
              <Text style={[styles.selectorMeta, { color: theme.textSub }]}>
                AI {formatPercent(matched.ai_probability, 1)} |{" "}
                {formatNumber(matched.word_count)} từ |{" "}
                {formatCompactDate(matched.timestamp)}
              </Text>
            </>
          ) : selectedId ? (
            <>
              <Text style={[styles.selectorTitle, { color: theme.text }]}>
                Lượt quét #{selectedId}
              </Text>
              <Text style={[styles.selectorMeta, { color: theme.textSub }]}>
                Đã chọn theo mã ID đồng bộ
              </Text>
            </>
          ) : (
            <Text style={[styles.selectorPlaceholder, { color: theme.textMuted }]}>
              Chọn 1 bài quét từ Lịch sử...
            </Text>
          )}
        </View>
        <ChevronDown size={18} color={theme.textSub} />
      </Pressable>
    );
  };

  const diffItems: VersionDiffItem[] = result?.comparison?.diff_items ?? [];
  const displayedDiffs =
    diffFilter === "changed"
      ? diffItems.filter((d) => d.status !== "unchanged_safe")
      : diffItems;

  return (
    <ScreenContainer>
      {renderTopBar()}

      <SegmentedControl
        value={mode}
        onChange={(next) => {
          setMode(next);
          setValidationError(null);
        }}
        options={[
          { value: "history", label: "Từ Lịch sử" },
          { value: "text", label: "Dán 2 đoạn văn bản" },
        ]}
      />

      {mode === "history" ? (
        <Card style={styles.inputCard}>
          <SectionHeader
            title="Chọn 2 lượt quét để đối chiếu"
            subtitle={
              historyQuery.isLoading
                ? "Đang tải 40 bài quét gần nhất..."
                : `Sẵn sàng ${formatNumber(historyItems.length)} bản ghi gần nhất`
            }
            right={
              <Pressable
                onPress={handleSwap}
                style={[
                  styles.swapBtn,
                  { backgroundColor: theme.secondaryBg, borderColor: theme.border },
                ]}
              >
                <ArrowLeftRight size={15} color={theme.text} />
                <Text style={[styles.swapText, { color: theme.text }]}>Đổi</Text>
              </Pressable>
            }
          />

          {historyQuery.isError ? (
            <ErrorState
              message={
                historyQuery.error instanceof Error
                  ? historyQuery.error.message
                  : "Không thể tải danh sách lịch sử."
              }
              onRetry={() => historyQuery.refetch()}
            />
          ) : (
            <View style={styles.selectorStack}>
              {renderSelectorBox("Bản cũ (Phiên bản 1)", oldScanId, "old")}
              {renderSelectorBox("Bản mới (Phiên bản 2)", newScanId, "new")}
            </View>
          )}
        </Card>
      ) : (
        <Card style={styles.inputCard}>
          <SectionHeader
            title="Nhập trực tiếp 2 phiên bản văn bản"
            right={
              <Pressable
                onPress={handleSwap}
                style={[
                  styles.swapBtn,
                  { backgroundColor: theme.secondaryBg, borderColor: theme.border },
                ]}
              >
                <ArrowLeftRight size={15} color={theme.text} />
                <Text style={[styles.swapText, { color: theme.text }]}>Đổi</Text>
              </Pressable>
            }
          />

          <TextField
            label={`Bản nháp cũ (${formatNumber(countWords(oldText))} từ)`}
            multiline
            value={oldText}
            onChangeText={setOldText}
            placeholder="Dán nội dung bản nháp ban đầu tại đây (tối thiểu 10 ký tự)..."
          />

          <TextField
            label={`Bản chỉnh sửa mới (${formatNumber(countWords(newText))} từ)`}
            multiline
            value={newText}
            onChangeText={setNewText}
            placeholder="Dán nội dung bản đã chỉnh sửa tại đây (tối thiểu 10 ký tự)..."
          />
        </Card>
      )}

      {validationError ? (
        <View
          style={[
            styles.errorBox,
            { backgroundColor: theme.dangerBg, borderColor: theme.dangerBorder },
          ]}
        >
          <Text style={[styles.errorText, { color: theme.danger }]}>
            {validationError}
          </Text>
        </View>
      ) : null}

      <AppButton
        label="Đối chiếu 2 phiên bản"
        onPress={handleRunCompare}
        loading={compareMutation.isPending}
        icon={<GitCompareArrows size={17} color={theme.primaryText} />}
      />

      {compareMutation.isPending && !result ? (
        <LoadingBlock message="Đang phân tích và đối chiếu từng câu giữa 2 phiên bản..." />
      ) : null}

      {result ? (
        <>
          {/* Summary Verdict Card */}
          <Card style={styles.resultCard}>
            <SectionHeader
              title="Tổng kết đối chiếu"
              subtitle={`Xử lý trong ${formatNumber(result.processing_time_ms)} ms`}
              right={
                <StatusBadge
                  label={
                    result.comparison.delta_ai_pct > 0
                      ? `+${result.comparison.delta_ai_pct.toFixed(1)}% AI`
                      : `${result.comparison.delta_ai_pct.toFixed(1)}% AI`
                  }
                  tone={getSummaryTone(result.comparison.summary_tone)}
                />
              }
            />

            <View style={styles.compareScoreRow}>
              <View
                style={[
                  styles.scoreBox,
                  { backgroundColor: theme.bgSubtle, borderColor: theme.border },
                ]}
              >
                <Text
                  numberOfLines={1}
                  style={[styles.scoreBoxTitle, { color: theme.textMuted }]}
                >
                  {stripLeadingSymbols(result.old_meta.title) || "Bản cũ"}
                </Text>
                <Text style={[styles.scoreBoxPct, { color: theme.text }]}>
                  {result.comparison.old_ai_pct.toFixed(1)}%
                </Text>
                <Text style={[styles.scoreBoxSub, { color: theme.textSub }]}>
                  {formatNumber(result.comparison.old_word_count)} từ
                </Text>
              </View>

              <ArrowRight size={20} color={theme.textMuted} />

              <View
                style={[
                  styles.scoreBox,
                  { backgroundColor: theme.bgSubtle, borderColor: theme.border },
                ]}
              >
                <Text
                  numberOfLines={1}
                  style={[styles.scoreBoxTitle, { color: theme.textMuted }]}
                >
                  {stripLeadingSymbols(result.new_meta.title) || "Bản mới"}
                </Text>
                <Text
                  style={[
                    styles.scoreBoxPct,
                    {
                      color:
                        result.comparison.summary_tone === "improved"
                          ? theme.success
                          : result.comparison.summary_tone === "worse"
                          ? theme.danger
                          : theme.text,
                    },
                  ]}
                >
                  {result.comparison.new_ai_pct.toFixed(1)}%
                </Text>
                <Text style={[styles.scoreBoxSub, { color: theme.textSub }]}>
                  {formatNumber(result.comparison.new_word_count)} từ (
                  {result.comparison.word_delta >= 0
                    ? `+${result.comparison.word_delta}`
                    : result.comparison.word_delta}
                  )
                </Text>
              </View>
            </View>

            <View
              style={[
                styles.verdictBanner,
                { backgroundColor: theme.bgSubtle, borderColor: theme.border },
              ]}
            >
              <Text style={[styles.verdictText, { color: theme.text }]}>
                {stripLeadingSymbols(result.comparison.summary_verdict)}
              </Text>
            </View>

            <Divider />

            <View style={styles.countsGrid}>
              <View
                style={[
                  styles.countCell,
                  { backgroundColor: theme.successBg, borderColor: theme.successBorder },
                ]}
              >
                <Text style={[styles.countNum, { color: theme.success }]}>
                  {formatNumber(result.comparison.improved_count)}
                </Text>
                <Text style={[styles.countLbl, { color: theme.textSub }]}>
                  Đã cải thiện
                </Text>
              </View>

              <View
                style={[
                  styles.countCell,
                  { backgroundColor: theme.dangerBg, borderColor: theme.dangerBorder },
                ]}
              >
                <Text style={[styles.countNum, { color: theme.danger }]}>
                  {formatNumber(result.comparison.remaining_risk_count)}
                </Text>
                <Text style={[styles.countLbl, { color: theme.textSub }]}>
                  Còn rủi ro
                </Text>
              </View>

              <View
                style={[
                  styles.countCell,
                  { backgroundColor: theme.bgSubtle, borderColor: theme.border },
                ]}
              >
                <Text style={[styles.countNum, { color: theme.text }]}>
                  {formatNumber(result.comparison.unchanged_safe_count)}
                </Text>
                <Text style={[styles.countLbl, { color: theme.textSub }]}>
                  Giữ an toàn
                </Text>
              </View>

              <View
                style={[
                  styles.countCell,
                  { backgroundColor: theme.infoBg, borderColor: theme.infoBorder },
                ]}
              >
                <Text style={[styles.countNum, { color: theme.info }]}>
                  {formatNumber(result.comparison.added_safe_count)}
                </Text>
                <Text style={[styles.countLbl, { color: theme.textSub }]}>
                  Thêm an toàn
                </Text>
              </View>

              <View
                style={[
                  styles.countCell,
                  { backgroundColor: theme.warningBg, borderColor: theme.warningBorder },
                ]}
              >
                <Text style={[styles.countNum, { color: theme.warning }]}>
                  {formatNumber(result.comparison.added_risk_count)}
                </Text>
                <Text style={[styles.countLbl, { color: theme.textSub }]}>
                  Thêm rủi ro
                </Text>
              </View>

              <View
                style={[
                  styles.countCell,
                  { backgroundColor: theme.bgSubtle, borderColor: theme.border },
                ]}
              >
                <Text style={[styles.countNum, { color: theme.text }]}>
                  {formatNumber(result.comparison.removed_count)}
                </Text>
                <Text style={[styles.countLbl, { color: theme.textSub }]}>
                  Đã lược bỏ
                </Text>
              </View>
            </View>
          </Card>

          {/* Sentence Diff Cards */}
          <Card style={styles.resultCard}>
            <SectionHeader
              title={`Đối chiếu từng câu (${formatNumber(diffItems.length)})`}
              right={
                <View style={styles.filterRow}>
                  <Pressable
                    onPress={() => setDiffFilter("all")}
                    style={[
                      styles.miniFilterBtn,
                      {
                        backgroundColor:
                          diffFilter === "all" ? theme.primaryBg : theme.bgSubtle,
                        borderColor:
                          diffFilter === "all" ? theme.primaryBg : theme.border,
                      },
                    ]}
                  >
                    <Text
                      style={[
                        styles.miniFilterText,
                        {
                          color:
                            diffFilter === "all"
                              ? theme.primaryText
                              : theme.textSub,
                        },
                      ]}
                    >
                      Tất cả
                    </Text>
                  </Pressable>
                  <Pressable
                    onPress={() => setDiffFilter("changed")}
                    style={[
                      styles.miniFilterBtn,
                      {
                        backgroundColor:
                          diffFilter === "changed"
                            ? theme.primaryBg
                            : theme.bgSubtle,
                        borderColor:
                          diffFilter === "changed" ? theme.primaryBg : theme.border,
                      },
                    ]}
                  >
                    <Text
                      style={[
                        styles.miniFilterText,
                        {
                          color:
                            diffFilter === "changed"
                              ? theme.primaryText
                              : theme.textSub,
                        },
                      ]}
                    >
                      Thay đổi / Rủi ro
                    </Text>
                  </Pressable>
                </View>
              }
            />

            {displayedDiffs.length === 0 ? (
              <EmptyState
                title="Không có câu nào khớp bộ lọc"
                description="Toàn bộ câu đều giữ nguyên trạng thái tự nhiên."
              />
            ) : (
              <View style={styles.diffList}>
                {displayedDiffs.map((item, idx) => {
                  const meta = getDiffStatusMeta(item.status);
                  const pctInfo =
                    item.old_ai_pct !== null && item.new_ai_pct !== null
                      ? `${item.old_ai_pct.toFixed(0)}% -> ${item.new_ai_pct.toFixed(0)}%`
                      : item.new_ai_pct !== null
                      ? `Mới: ${item.new_ai_pct.toFixed(0)}%`
                      : item.old_ai_pct !== null
                      ? `Cũ: ${item.old_ai_pct.toFixed(0)}%`
                      : "";

                  return (
                    <View
                      key={idx}
                      style={[
                        styles.diffCard,
                        { backgroundColor: theme.bgSubtle, borderColor: theme.border },
                      ]}
                    >
                      <View style={styles.diffHead}>
                        <StatusBadge label={meta.label} tone={meta.tone} />
                        {pctInfo ? (
                          <Text style={[styles.diffPct, { color: theme.textSub }]}>
                            {pctInfo}
                            {item.delta_pct !== null
                              ? ` (${item.delta_pct > 0 ? "+" : ""}${item.delta_pct.toFixed(1)}%)`
                              : ""}
                          </Text>
                        ) : null}
                      </View>

                      {item.old_sentence ? (
                        <View
                          style={[
                            styles.diffSideBox,
                            { backgroundColor: theme.card, borderColor: theme.border },
                          ]}
                        >
                          <Text style={[styles.diffSideLabel, { color: theme.textMuted }]}>
                            Bản cũ
                          </Text>
                          <Text
                            style={[
                              styles.diffSentence,
                              {
                                color:
                                  item.status === "removed"
                                    ? theme.textMuted
                                    : theme.textSub,
                              },
                            ]}
                          >
                            {item.old_sentence}
                          </Text>
                        </View>
                      ) : null}

                      {item.new_sentence ? (
                        <View
                          style={[
                            styles.diffSideBox,
                            { backgroundColor: theme.card, borderColor: theme.border },
                          ]}
                        >
                          <Text style={[styles.diffSideLabel, { color: theme.textMuted }]}>
                            Bản mới
                          </Text>
                          <Text style={[styles.diffSentence, { color: theme.text }]}>
                            {item.new_sentence}
                          </Text>
                        </View>
                      ) : null}
                    </View>
                  );
                })}
              </View>
            )}
          </Card>
        </>
      ) : null}

      {/* History Picker Modal */}
      <Modal
        visible={pickerTarget !== null}
        animationType="slide"
        transparent
        onRequestClose={() => setPickerTarget(null)}
      >
        <KeyboardAvoidingView
          behavior={Platform.OS === "ios" ? "padding" : undefined}
          style={[styles.modalOverlay, { backgroundColor: theme.overlay }]}
        >
          <View
            style={[
              styles.modalSheet,
              { backgroundColor: theme.card, borderColor: theme.border },
            ]}
          >
            <View style={styles.modalHeader}>
              <Text style={[styles.modalTitle, { color: theme.text }]}>
                {pickerTarget === "old"
                  ? "Chọn Bản cũ (Phiên bản 1)"
                  : "Chọn Bản mới (Phiên bản 2)"}
              </Text>
              <Pressable
                onPress={() => setPickerTarget(null)}
                hitSlop={8}
                accessibilityLabel="Đóng hộp thoại"
              >
                <X size={20} color={theme.text} />
              </Pressable>
            </View>

            <View
              style={[
                styles.modalSearchBox,
                { backgroundColor: theme.bgSubtle, borderColor: theme.border },
              ]}
            >
              <Search size={16} color={theme.textMuted} />
              <TextInput
                value={modalSearch}
                onChangeText={setModalSearch}
                placeholder="Tìm nhanh theo tiêu đề hoặc mã ID..."
                placeholderTextColor={theme.textMuted}
                style={[styles.modalSearchInput, { color: theme.text }]}
              />
            </View>

            <FlatList
              data={filteredModalItems}
              keyExtractor={(item) => String(item.id)}
              keyboardShouldPersistTaps="handled"
              contentContainerStyle={styles.modalListContent}
              ListEmptyComponent={
                <Text style={[styles.emptyModalText, { color: theme.textSub }]}>
                  Không có bản ghi phù hợp.
                </Text>
              }
              renderItem={({ item }) => {
                const isSelected =
                  (pickerTarget === "old" && oldScanId === item.id) ||
                  (pickerTarget === "new" && newScanId === item.id);
                return (
                  <Pressable
                    onPress={() => {
                      if (pickerTarget === "old") setOldScanId(item.id);
                      else if (pickerTarget === "new") setNewScanId(item.id);
                      setPickerTarget(null);
                    }}
                    style={[
                      styles.modalRow,
                      {
                        backgroundColor: isSelected
                          ? theme.secondaryBg
                          : theme.bgSubtle,
                        borderColor: isSelected
                          ? theme.borderStrong
                          : theme.border,
                      },
                    ]}
                  >
                    <View style={styles.flex1}>
                      <Text
                        numberOfLines={1}
                        style={[styles.modalRowTitle, { color: theme.text }]}
                      >
                        #{item.id} — {stripLeadingSymbols(item.title)}
                      </Text>
                      <Text style={[styles.modalRowMeta, { color: theme.textSub }]}>
                        AI {formatPercent(item.ai_probability, 1)} |{" "}
                        {formatNumber(item.word_count)} từ |{" "}
                        {formatCompactDate(item.timestamp)}
                      </Text>
                    </View>
                    {isSelected ? <Check size={17} color={theme.text} /> : null}
                  </Pressable>
                );
              }}
            />
          </View>
        </KeyboardAvoidingView>
      </Modal>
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
  inputCard: {
    gap: 12,
  },
  swapBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    borderWidth: 1,
    borderRadius: RADIUS.full,
    paddingHorizontal: 10,
    paddingVertical: 6,
  },
  swapText: {
    fontSize: 12,
    fontWeight: "600",
  },
  selectorStack: {
    gap: 10,
  },
  selectorBox: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 12,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 10,
  },
  selectorLabel: {
    fontSize: 11.5,
    fontWeight: "600",
    marginBottom: 3,
  },
  selectorTitle: {
    fontSize: 14,
    fontWeight: "700",
  },
  selectorMeta: {
    fontSize: 12,
    marginTop: 2,
  },
  selectorPlaceholder: {
    fontSize: 13.5,
    paddingVertical: 2,
  },
  errorBox: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 12,
  },
  errorText: {
    fontSize: 13,
    lineHeight: 18,
  },
  resultCard: {
    gap: 12,
  },
  compareScoreRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  scoreBox: {
    flex: 1,
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 12,
    gap: 4,
  },
  scoreBoxTitle: {
    fontSize: 12,
    fontWeight: "600",
  },
  scoreBoxPct: {
    fontSize: 21,
    fontWeight: "800",
    fontVariant: ["tabular-nums"],
  },
  scoreBoxSub: {
    fontSize: 11.5,
  },
  verdictBanner: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 12,
  },
  verdictText: {
    fontSize: 13.5,
    fontWeight: "600",
    lineHeight: 19,
  },
  countsGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
  },
  countCell: {
    width: "31.5%",
    borderWidth: 1,
    borderRadius: RADIUS.md,
    paddingVertical: 10,
    paddingHorizontal: 8,
    alignItems: "center",
    gap: 2,
  },
  countNum: {
    fontSize: 17,
    fontWeight: "800",
    fontVariant: ["tabular-nums"],
  },
  countLbl: {
    fontSize: 11,
    fontWeight: "600",
    textAlign: "center",
  },
  filterRow: {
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
  diffList: {
    gap: 10,
  },
  diffCard: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 12,
    gap: 8,
  },
  diffHead: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
  },
  diffPct: {
    fontSize: 11.5,
    fontWeight: "600",
    fontVariant: ["tabular-nums"],
  },
  diffSideBox: {
    borderWidth: 1,
    borderRadius: RADIUS.sm,
    padding: 10,
    gap: 3,
  },
  diffSideLabel: {
    fontSize: 11,
    fontWeight: "700",
    textTransform: "uppercase",
  },
  diffSentence: {
    fontSize: 13,
    lineHeight: 19,
  },
  modalOverlay: {
    flex: 1,
    justifyContent: "flex-end",
  },
  modalSheet: {
    maxHeight: "82%",
    borderTopLeftRadius: RADIUS.xl,
    borderTopRightRadius: RADIUS.xl,
    borderWidth: 1,
    padding: SPACING.lg,
    gap: 12,
  },
  modalHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
  },
  modalTitle: {
    fontSize: 16,
    fontWeight: "700",
  },
  modalSearchBox: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    paddingHorizontal: 12,
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  modalSearchInput: {
    flex: 1,
    fontSize: 14,
    paddingVertical: 10,
  },
  modalListContent: {
    gap: 8,
    paddingBottom: 24,
  },
  modalRow: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 12,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  },
  modalRowTitle: {
    fontSize: 14,
    fontWeight: "700",
  },
  modalRowMeta: {
    fontSize: 12,
    marginTop: 2,
  },
  emptyModalText: {
    textAlign: "center",
    paddingVertical: 20,
    fontSize: 13.5,
  },
});
