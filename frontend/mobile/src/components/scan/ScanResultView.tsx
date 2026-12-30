import React, { useState } from "react";
import { StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
  ChevronRight,
  Cpu,
  FileText,
  GraduationCap,
  Info,
  Lock,
  ShieldCheck,
  SlidersHorizontal,
  TriangleAlert,
  UserCheck,
} from "lucide-react-native";
import { apiRequest } from "../../api/client";
import type {
  AuthResponse,
  DetectFullResponse,
  HighlightColor,
  SentenceResult,
} from "../../api/types";
import { useAuthStore } from "../../stores/authStore";
import { RADIUS, SPACING, useAppTheme } from "../../theme/theme";
import {
  formatNumber,
  formatPercent,
  getRiskMeta,
  stripLeadingSymbols,
} from "../../utils/formatters";
import {
  AppButton,
  Card,
  Divider,
  SectionHeader,
  SegmentedControl,
  StatusBadge,
} from "../ui/Primitives";
import { VerdictRing } from "./VerdictRing";

type SentenceViewMode = "inline" | "list";

interface ScanResultViewProps {
  data: DetectFullResponse;
}

function clampPct(value: number | null | undefined): number {
  const n = Number(value);
  if (!Number.isFinite(n)) return 0;
  return Math.max(0, Math.min(100, n));
}

function getSentenceAiPct(sentence: SentenceResult): string {
  if (sentence.ai_percentage && sentence.ai_percentage.trim()) {
    return sentence.ai_percentage.trim();
  }
  return formatPercent(sentence.ai_probability, 1);
}

export function ScanResultView({ data }: ScanResultViewProps) {
  const theme = useAppTheme();
  const router = useRouter();
  const queryClient = useQueryClient();
  const user = useAuthStore((s) => s.user);
  const setSession = useAuthStore((s) => s.setSession);

  const [sentenceMode, setSentenceMode] = useState<SentenceViewMode>("inline");
  const [demoLoadingRole, setDemoLoadingRole] = useState<
    "teacher" | "student" | null
  >(null);
  const [demoError, setDemoError] = useState<string | null>(null);

  const isLoggedInScan = !data.guest_mode && Boolean(user);

  const totalSentences =
    data.sentence_summary?.total_sentences ?? data.sentences.length;
  const redCount =
    data.sentence_summary?.ai_hotspots_red ??
    data.sentences.filter((s) => s.highlight_color === "red").length;
  const yellowCount =
    data.sentence_summary?.ai_suspicious_yellow ??
    data.sentences.filter((s) => s.highlight_color === "yellow").length;
  const greenCount =
    data.sentence_summary?.human_green ??
    data.sentences.filter((s) => s.highlight_color === "green").length;
  const sumDistribution = Math.max(redCount + yellowCount + greenCount, 1);

  const burstiness = clampPct(data.xai_metrics?.burstiness_score);
  const perplexity = clampPct(data.xai_metrics?.perplexity_score);
  const mattr = clampPct(data.xai_metrics?.lexical_diversity);

  const resolveMetricColor = (score0to100: number): string => {
    if (score0to100 >= 60) return theme.success;
    if (score0to100 >= 38) return theme.warning;
    return theme.danger;
  };

  const getHighlightColors = (
    color: HighlightColor
  ): { bg: string; fg: string; border: string } => {
    if (color === "red") {
      return {
        bg: theme.isDark
          ? "rgba(248, 113, 113, 0.24)"
          : "rgba(220, 38, 38, 0.14)",
        fg: theme.danger,
        border: theme.dangerBorder,
      };
    }
    if (color === "yellow") {
      return {
        bg: theme.isDark
          ? "rgba(251, 191, 36, 0.22)"
          : "rgba(217, 119, 6, 0.16)",
        fg: theme.warning,
        border: theme.warningBorder,
      };
    }
    return {
      bg: theme.isDark
        ? "rgba(52, 211, 153, 0.18)"
        : "rgba(5, 150, 105, 0.13)",
      fg: theme.success,
      border: theme.successBorder,
    };
  };

  const handleDemoLogin = async (role: "teacher" | "student") => {
    setDemoError(null);
    setDemoLoadingRole(role);
    const email =
      role === "teacher" ? "giangvien@veritext.ai" : "sinhvien@veritext.ai";
    try {
      const res = await apiRequest<AuthResponse>("/api/v1/auth/login", {
        method: "POST",
        skipAuth: true,
        timeoutMs: 15000,
        body: { email, password: "123456" },
      });
      await setSession(res.access_token, res.user);
      queryClient.invalidateQueries({ queryKey: ["history"] }).catch(() => undefined);
      queryClient.invalidateQueries({ queryKey: ["stats"] }).catch(() => undefined);
    } catch (err: unknown) {
      const msg =
        err instanceof Error
          ? err.message
          : "Không thể đăng nhập tài khoản dùng thử.";
      setDemoError(msg);
    } finally {
      setDemoLoadingRole(null);
    }
  };

  const bypass = data.bypass_report;
  const bypassRiskMeta = getRiskMeta(bypass?.risk_level);
  const ocrReport = data.ocr_report;
  const filterReport = data.filter_report;
  const readability = data.readability_report;
  const cliches = data.xai_metrics?.ai_cliches ?? [];
  const bullets = data.xai_metrics?.explanation_bullets ?? [];
  const hasShortTextWarn = Boolean(
    data.short_text_warning || data.xai_metrics?.short_text_warning
  );
  const shortTextMessage =
    data.short_text_message || data.xai_metrics?.short_text_message || "";
  const codeSwitchingNote =
    data.code_switching_note || data.xai_metrics?.code_switching_note || "";

  return (
    <View style={styles.root}>
      {/* 1. TỔNG QUAN KẾT QUẢ */}
      <Card>
        <VerdictRing
          aiProbability={data.overall.ai_probability}
          label={data.overall.label}
          language={data.overall.language}
          authorshipTier={data.authorship_tier}
          detectedModel={data.overall.detected_model}
          presetUsed={data.overall.preset_used}
        />

        <Divider />

        <View style={styles.metricsGrid}>
          <View
            style={[
              styles.metricTile,
              { backgroundColor: theme.bgSubtle, borderColor: theme.border },
            ]}
          >
            <Text style={[styles.metricLabel, { color: theme.textMuted }]}>
              Xác suất Người
            </Text>
            <Text style={[styles.metricValue, { color: theme.text }]}>
              {formatPercent(data.overall.human_probability, 1)}
            </Text>
          </View>

          <View
            style={[
              styles.metricTile,
              { backgroundColor: theme.bgSubtle, borderColor: theme.border },
            ]}
          >
            <Text style={[styles.metricLabel, { color: theme.textMuted }]}>
              Độ tin cậy
            </Text>
            <Text
              style={[styles.metricValue, { color: theme.text }]}
              numberOfLines={1}
            >
              {stripLeadingSymbols(data.overall.confidence) || "--"}
            </Text>
          </View>

          <View
            style={[
              styles.metricTile,
              { backgroundColor: theme.bgSubtle, borderColor: theme.border },
            ]}
          >
            <Text style={[styles.metricLabel, { color: theme.textMuted }]}>
              Thời gian xử lý
            </Text>
            <Text style={[styles.metricValue, { color: theme.text }]}>
              {Math.round(
                data.total_processing_time_ms ||
                  data.overall.inference_time_ms ||
                  0
              )}{" "}
              ms{data.cache_hit ? " · Cache" : ""}
            </Text>
          </View>

          <View
            style={[
              styles.metricTile,
              { backgroundColor: theme.bgSubtle, borderColor: theme.border },
            ]}
          >
            <Text style={[styles.metricLabel, { color: theme.textMuted }]}>
              Số câu
            </Text>
            <Text style={[styles.metricValue, { color: theme.text }]}>
              {formatNumber(totalSentences)}
            </Text>
          </View>
        </View>

        {data.filename || data.audit_code ? (
          <View
            style={[
              styles.metaFooter,
              { borderTopColor: theme.border },
            ]}
          >
            {data.filename ? (
              <View style={styles.metaFooterItem}>
                <FileText size={13} color={theme.textSub} />
                <Text
                  style={[styles.metaFooterText, { color: theme.textSub }]}
                  numberOfLines={1}
                >
                  {data.filename}
                </Text>
              </View>
            ) : null}
            {data.audit_code ? (
              <View style={styles.metaFooterItem}>
                <ShieldCheck size={13} color={theme.success} />
                <Text
                  style={[styles.metaFooterCode, { color: theme.text }]}
                  selectable
                >
                  {data.audit_code}
                </Text>
              </View>
            ) : null}
          </View>
        ) : null}
      </Card>

      {/* 1B. LƯU Ý HỌC THUẬT — CHỈ MANG TÍNH THAM KHẢO */}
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
            Lưu ý học thuật — Chỉ mang tính tham khảo
          </Text>
          <Text style={[styles.disclaimerBody, { color: theme.textSub }]}>
            Kết quả phân tích chỉ hỗ trợ sàng lọc ban đầu. Không nên chỉ dựa vào
            tỷ lệ % AI này để đánh giá hay kết luận toàn bộ bài làm của sinh
            viên; hãy kết hợp đọc ngữ cảnh từng câu và trao đổi trực tiếp.
          </Text>
        </View>
      </View>

      {/* 1C. CẢNH BÁO VĂN BẢN NGẮN (< 35 TỪ) & CHÚ THÍCH TRỘN SONG NGỮ */}
      {hasShortTextWarn && shortTextMessage ? (
        <Card
          style={[
            styles.infoBanner,
            {
              backgroundColor: theme.warningBg,
              borderColor: theme.warningBorder,
            },
          ]}
        >
          <View style={styles.infoBannerRow}>
            <TriangleAlert size={16} color={theme.warning} />
            <View style={styles.flex1}>
              <Text style={[styles.infoBannerTitle, { color: theme.warning }]}>
                Cảnh báo độ dài văn bản ngắn (&lt; 35 từ)
              </Text>
              <Text style={[styles.infoBannerText, { color: theme.textSub }]}>
                {stripLeadingSymbols(shortTextMessage)}
              </Text>
            </View>
          </View>
        </Card>
      ) : null}

      {codeSwitchingNote ? (
        <Card
          style={[
            styles.infoBanner,
            {
              backgroundColor: theme.infoBg,
              borderColor: theme.infoBorder,
            },
          ]}
        >
          <View style={styles.infoBannerRow}>
            <Info size={16} color={theme.info} />
            <View style={styles.flex1}>
              <Text style={[styles.infoBannerTitle, { color: theme.info }]}>
                Định tuyến văn bản trộn song ngữ Anh – Việt
              </Text>
              <Text style={[styles.infoBannerText, { color: theme.textSub }]}>
                {stripLeadingSymbols(codeSwitchingNote)}
              </Text>
            </View>
          </View>
        </Card>
      ) : null}

      {/* 2. CẢNH BÁO ANTI-BYPASS */}
      {bypass?.has_bypass_warning ? (
        <Card
          style={{
            backgroundColor: theme.dangerBg,
            borderColor: theme.dangerBorder,
          }}
        >
          <View style={styles.bannerHeader}>
            <View style={styles.bannerTitleRow}>
              <TriangleAlert size={18} color={theme.danger} />
              <Text style={[styles.bannerTitle, { color: theme.danger }]}>
                Cảnh báo Anti-Bypass
              </Text>
            </View>
            <StatusBadge
              label={bypassRiskMeta.label}
              tone={bypassRiskMeta.tone === "neutral" ? "danger" : bypassRiskMeta.tone}
            />
          </View>

          {bypass.summary ? (
            <Text style={[styles.bannerBody, { color: theme.text }]}>
              {stripLeadingSymbols(bypass.summary)}
            </Text>
          ) : null}

          <View style={styles.bypassStatsRow}>
            {Number(bypass.zero_width_count) > 0 ? (
              <Text style={[styles.bypassStatText, { color: theme.textSub }]}>
                Ký tự ẩn: {formatNumber(bypass.zero_width_count)}
              </Text>
            ) : null}
            {Number(bypass.homoglyph_count) > 0 ? (
              <Text style={[styles.bypassStatText, { color: theme.textSub }]}>
                Đồng hình: {formatNumber(bypass.homoglyph_count)}
              </Text>
            ) : null}
            {Number(bypass.weird_space_count) > 0 ? (
              <Text style={[styles.bypassStatText, { color: theme.textSub }]}>
                Khoảng trắng lạ: {formatNumber(bypass.weird_space_count)}
              </Text>
            ) : null}
          </View>

          {bypass.flagged_samples && bypass.flagged_samples.length > 0 ? (
            <View style={styles.chipWrap}>
              {bypass.flagged_samples.slice(0, 6).map((sample, idx) => (
                <View
                  key={`${sample}-${idx}`}
                  style={[
                    styles.chip,
                    {
                      backgroundColor: theme.card,
                      borderColor: theme.dangerBorder,
                    },
                  ]}
                >
                  <Text
                    style={[styles.chipText, { color: theme.danger }]}
                    numberOfLines={1}
                  >
                    {sample}
                  </Text>
                </View>
              ))}
            </View>
          ) : null}
        </Card>
      ) : null}

      {/* 3. BÁO CÁO OCR & BỘ LỌC HỌC THUẬT */}
      {ocrReport?.ocr_used ? (
        <Card
          style={[
            styles.infoBanner,
            { backgroundColor: theme.infoBg, borderColor: theme.infoBorder },
          ]}
        >
          <View style={styles.infoBannerRow}>
            <Cpu size={16} color={theme.info} />
            <View style={styles.flex1}>
              <Text style={[styles.infoBannerTitle, { color: theme.info }]}>
                Trích xuất văn bản OCR ({(ocrReport.source_extension || "").toUpperCase() || "IMAGE"})
              </Text>
              <Text style={[styles.infoBannerText, { color: theme.textSub }]}>
                {ocrReport.ocr_note
                  ? stripLeadingSymbols(ocrReport.ocr_note)
                  : ocrReport.ocr_total_pages
                    ? `Đã nhận diện ${ocrReport.ocr_pages || 0}/${ocrReport.ocr_total_pages} trang tài liệu.`
                    : "Đã chạy bộ đọc quang học ngoại tuyến EasyOCR trước khi phân tích."}
              </Text>
            </View>
          </View>
        </Card>
      ) : null}

      {filterReport?.filter_applied ? (
        <Card
          style={[
            styles.infoBanner,
            { backgroundColor: theme.bgSubtle, borderColor: theme.borderStrong },
          ]}
        >
          <View style={styles.infoBannerRow}>
            <SlidersHorizontal size={16} color={theme.text} />
            <View style={styles.flex1}>
              <Text style={[styles.infoBannerTitle, { color: theme.text }]}>
                Bộ lọc học thuật đã kích hoạt
              </Text>
              <Text style={[styles.infoBannerText, { color: theme.textSub }]}>
                {filterReport.filter_summary
                  ? stripLeadingSymbols(filterReport.filter_summary)
                  : `Đã lọc ${filterReport.quotes_removed_count ?? filterReport.quotes_removed ?? 0} trích dẫn${(filterReport.references_stripped ?? filterReport.references_removed) ? " và phần Tài liệu tham khảo" : ""}.`}
              </Text>
            </View>
          </View>
        </Card>
      ) : null}

      {/* 4. BẰNG CHỨNG NGÔN NGỮ XAI */}
      <Card>
        <SectionHeader
          title="Vì sao hệ thống kết luận như vậy?"
          subtitle="Chỉ số ngôn ngữ học giải thích (XAI) kết hợp cùng mô hình PLM"
        />

        <View style={styles.xaiBars}>
          <XaiBarItem
            title="Burstiness (Nhịp điệu câu)"
            valueLabel={`${burstiness.toFixed(1)}/100`}
            subLabel={stripLeadingSymbols(data.xai_metrics?.burstiness_label)}
            percent={burstiness}
            barColor={resolveMetricColor(burstiness)}
          />
          <XaiBarItem
            title="Perplexity Proxy (Độ bất ngờ)"
            valueLabel={`${perplexity.toFixed(1)}/100`}
            subLabel={stripLeadingSymbols(data.xai_metrics?.perplexity_label)}
            percent={perplexity}
            barColor={resolveMetricColor(perplexity)}
          />
          <XaiBarItem
            title="MATTR (Độ đa dạng từ vựng)"
            valueLabel={`${mattr.toFixed(1)}%`}
            subLabel={
              data.xai_metrics?.ttr_score !== undefined
                ? `TTR: ${Number(data.xai_metrics.ttr_score).toFixed(1)}%`
                : "Đo bằng cửa sổ trượt chuẩn hóa"
            }
            percent={mattr}
            barColor={resolveMetricColor(mattr)}
          />
        </View>

        {cliches.length > 0 ? (
          <View style={styles.clicheSection}>
            <Text style={[styles.subHeading, { color: theme.text }]}>
              Cụm từ rập khuôn AI ({cliches.length})
            </Text>
            <View style={styles.chipWrap}>
              {cliches.map((c, idx) => (
                <View
                  key={`${c.phrase}-${idx}`}
                  style={[
                    styles.chip,
                    {
                      backgroundColor: theme.warningBg,
                      borderColor: theme.warningBorder,
                    },
                  ]}
                >
                  <Text style={[styles.chipText, { color: theme.warning }]}>
                    {c.phrase} ({c.count})
                  </Text>
                </View>
              ))}
            </View>
          </View>
        ) : null}

        {bullets.length > 0 ? (
          <View style={styles.bulletSection}>
            <Text style={[styles.subHeading, { color: theme.text }]}>
              Diễn giải chi tiết
            </Text>
            {bullets.map((b, idx) => (
              <View key={`bullet-${idx}`} style={styles.bulletRow}>
                <View
                  style={[styles.bulletDot, { backgroundColor: theme.textSub }]}
                />
                <Text style={[styles.bulletText, { color: theme.textSub }]}>
                  {stripLeadingSymbols(b)}
                </Text>
              </View>
            ))}
          </View>
        ) : null}
      </Card>

      {/* 5. PHÂN TÍCH CHUYÊN SÂU (CHỈ DÀNH CHO TÀI KHOẢN ĐÃ ĐĂNG NHẬP) */}
      {isLoggedInScan ? (
        <Card>
          <SectionHeader
            title="Phân tích chuyên sâu & Hồ sơ"
            subtitle="Đã lưu vào SQL Server kèm mã chứng thực QR"
          />

          {Array.isArray(data.section_breakdown) &&
          data.section_breakdown.length >= 2 ? (
            <View style={styles.proBlock}>
              <View style={styles.proLabelRow}>
                <BookOpen size={15} color={theme.text} />
                <Text style={[styles.subHeading, { color: theme.text }]}>
                  Bản đồ rủi ro theo Chương / Mục
                </Text>
              </View>
              <View style={styles.sectionList}>
                {data.section_breakdown.map((sec, idx) => {
                  const secPct = clampPct(sec.ai_probability * 100);
                  const secMeta = getRiskMeta(sec.risk_level);
                  const barColor =
                    secMeta.tone === "danger"
                      ? theme.danger
                      : secMeta.tone === "warning"
                        ? theme.warning
                        : theme.success;
                  return (
                    <View
                      key={`${sec.heading}-${idx}`}
                      style={[
                        styles.sectionRow,
                        {
                          backgroundColor: theme.bgSubtle,
                          borderColor: theme.border,
                        },
                      ]}
                    >
                      <View style={styles.sectionRowTop}>
                        <Text
                          style={[styles.sectionHeading, { color: theme.text }]}
                          numberOfLines={1}
                        >
                          {stripLeadingSymbols(sec.heading)}
                        </Text>
                        <Text style={[styles.sectionPct, { color: barColor }]}>
                          {sec.ai_percentage || `${secPct.toFixed(1)}%`}
                        </Text>
                      </View>
                      <View
                        style={[
                          styles.progressTrack,
                          { backgroundColor: theme.border },
                        ]}
                      >
                        <View
                          style={[
                            styles.progressFill,
                            { width: `${secPct}%`, backgroundColor: barColor },
                          ]}
                        />
                      </View>
                      <Text
                        style={[styles.sectionMeta, { color: theme.textMuted }]}
                      >
                        {formatNumber(sec.sentence_count)} câu ·{" "}
                        {formatNumber(sec.word_count)} từ · {secMeta.label}
                      </Text>
                    </View>
                  );
                })}
              </View>
            </View>
          ) : null}

          {readability ? (
            <View
              style={[
                styles.readabilityStrip,
                { backgroundColor: theme.bgSubtle, borderColor: theme.border },
              ]}
            >
              <View style={styles.readabilityCell}>
                <Text style={[styles.readLabel, { color: theme.textMuted }]}>
                  Thời gian đọc
                </Text>
                <Text style={[styles.readVal, { color: theme.text }]}>
                  {readability.reading_time_label || "--"}
                </Text>
              </View>
              <View style={styles.readabilityCell}>
                <Text style={[styles.readLabel, { color: theme.textMuted }]}>
                  TB từ/câu
                </Text>
                <Text style={[styles.readVal, { color: theme.text }]}>
                  {readability.avg_sentence_words ?? "--"}
                </Text>
              </View>
              <View style={styles.readabilityCell}>
                <Text style={[styles.readLabel, { color: theme.textMuted }]}>
                  Trích dẫn
                </Text>
                <Text style={[styles.readVal, { color: theme.text }]}>
                  {formatNumber(readability.citation_count)}
                </Text>
              </View>
              <View style={styles.readabilityCell}>
                <Text style={[styles.readLabel, { color: theme.textMuted }]}>
                  Câu rủi ro
                </Text>
                <Text style={[styles.readVal, { color: theme.danger }]}>
                  {formatNumber(readability.high_risk_sentence_count)} (
                  {Number(readability.high_risk_sentence_pct || 0).toFixed(0)}%)
                </Text>
              </View>
            </View>
          ) : null}

          {data.scan_id ? (
            <AppButton
              label="Xem chi tiết / Xuất PDF QR & Nhận xét"
              onPress={() => router.push(`/scan/${data.scan_id}`)}
              icon={<ChevronRight size={17} color={theme.primaryText} />}
              style={styles.detailBtn}
            />
          ) : null}
        </Card>
      ) : null}

      {/* 6. TÔ MÀU TỪNG CÂU (SENTENCE HIGHLIGHTER) */}
      <Card>
        <SectionHeader
          title="Soi câu nghi vấn AI"
          subtitle={`${redCount} câu rủi ro cao · ${yellowCount} cần xem xét · ${greenCount} tự viết`}
        />

        {/* Thanh phân bố tỷ lệ đỏ / vàng / xanh */}
        <View
          style={[
            styles.distBarTrack,
            { backgroundColor: theme.bgSubtle, borderColor: theme.border },
          ]}
        >
          {redCount > 0 ? (
            <View
              style={{
                flex: redCount / sumDistribution,
                backgroundColor: theme.danger,
              }}
            />
          ) : null}
          {yellowCount > 0 ? (
            <View
              style={{
                flex: yellowCount / sumDistribution,
                backgroundColor: theme.warning,
              }}
            />
          ) : null}
          {greenCount > 0 ? (
            <View
              style={{
                flex: greenCount / sumDistribution,
                backgroundColor: theme.success,
              }}
            />
          ) : null}
        </View>

        <View style={styles.legendRow}>
          <View style={styles.legendItem}>
            <View style={[styles.legendDot, { backgroundColor: theme.danger }]} />
            <Text style={[styles.legendText, { color: theme.textSub }]}>
              Nguy cơ cao ({redCount})
            </Text>
          </View>
          <View style={styles.legendItem}>
            <View style={[styles.legendDot, { backgroundColor: theme.warning }]} />
            <Text style={[styles.legendText, { color: theme.textSub }]}>
              Nghi vấn ({yellowCount})
            </Text>
          </View>
          <View style={styles.legendItem}>
            <View style={[styles.legendDot, { backgroundColor: theme.success }]} />
            <Text style={[styles.legendText, { color: theme.textSub }]}>
              An toàn ({greenCount})
            </Text>
          </View>
        </View>

        <SegmentedControl<SentenceViewMode>
          value={sentenceMode}
          onChange={setSentenceMode}
          options={[
            { value: "inline", label: "Mạch văn tô màu" },
            { value: "list", label: "Danh sách từng câu" },
          ]}
        />

        {data.sentences.length === 0 ? (
          <Text style={[styles.emptySentenceText, { color: theme.textMuted }]}>
            Chưa bóc tách được câu độc lập từ đoạn văn bản này.
          </Text>
        ) : sentenceMode === "inline" ? (
          <View
            style={[
              styles.inlineBox,
              { backgroundColor: theme.bgSubtle, borderColor: theme.border },
            ]}
          >
            <Text selectable style={[styles.inlineParagraph, { color: theme.text }]}>
              {data.sentences.map((s, idx) => {
                const palette = getHighlightColors(s.highlight_color);
                return (
                  <Text
                    key={`span-${s.sentence_index ?? idx}`}
                    style={{
                      backgroundColor: palette.bg,
                      color: theme.text,
                    }}
                  >
                    {s.sentence}
                    {idx < data.sentences.length - 1 ? " " : ""}
                  </Text>
                );
              })}
            </Text>
          </View>
        ) : (
          <View style={styles.sentenceList}>
            {data.sentences.map((s, idx) => {
              const palette = getHighlightColors(s.highlight_color);
              return (
                <View
                  key={`sent-${s.sentence_index ?? idx}`}
                  style={[
                    styles.sentenceCard,
                    {
                      backgroundColor: theme.bgSubtle,
                      borderColor: palette.border,
                    },
                  ]}
                >
                  <View style={styles.sentenceCardHead}>
                    <View
                      style={[
                        styles.aiTag,
                        {
                          backgroundColor: palette.bg,
                          borderColor: palette.border,
                        },
                      ]}
                    >
                      <Text style={[styles.aiTagText, { color: palette.fg }]}>
                        [{getSentenceAiPct(s)} AI]
                      </Text>
                    </View>
                    <Text
                      style={[styles.sentenceIdx, { color: theme.textMuted }]}
                    >
                      Câu {s.sentence_index ?? idx + 1}
                    </Text>
                  </View>
                  <Text
                    selectable
                    style={[styles.sentenceBody, { color: theme.text }]}
                  >
                    {s.sentence}
                  </Text>
                </View>
              );
            })}
          </View>
        )}
      </Card>

      {/* 7. BANNER NÂNG CẤP DÀNH CHO KHÁCH (OPTION 2 RBAC) */}
      {!user ? (
        <Card
          style={{
            backgroundColor: theme.cardElevated,
            borderColor: theme.borderStrong,
          }}
        >
          <View style={styles.guestHeader}>
            <View
              style={[
                styles.guestIconBox,
                { backgroundColor: theme.secondaryBg, borderColor: theme.border },
              ]}
            >
              <Lock size={18} color={theme.text} />
            </View>
            <View style={styles.flex1}>
              <Text style={[styles.guestTitle, { color: theme.text }]}>
                Đang dùng chế độ Khách
              </Text>
              <Text style={[styles.guestDesc, { color: theme.textSub }]}>
                Chế độ Khách — Không lưu SQL Server. Đăng nhập để lưu lịch sử, xem Bản đồ Chương/Mục, So sánh 2 bản và xuất Biên bản PDF + QR
              </Text>
            </View>
          </View>

          {demoError ? (
            <Text style={[styles.demoErrText, { color: theme.danger }]}>
              {demoError}
            </Text>
          ) : null}

          <View style={styles.guestBtns}>
            <AppButton
              label="Đăng nhập"
              onPress={() => router.push("/auth")}
              disabled={demoLoadingRole !== null}
            />
            <View style={styles.guestDemoRow}>
              <AppButton
                label="Dùng thử Giảng viên"
                variant="secondary"
                compact
                loading={demoLoadingRole === "teacher"}
                disabled={demoLoadingRole !== null}
                onPress={() => handleDemoLogin("teacher")}
                icon={<GraduationCap size={15} color={theme.secondaryText} />}
                style={styles.flex1}
              />
              <AppButton
                label="Dùng thử Sinh viên"
                variant="outline"
                compact
                loading={demoLoadingRole === "student"}
                disabled={demoLoadingRole !== null}
                onPress={() => handleDemoLogin("student")}
                icon={<UserCheck size={15} color={theme.text} />}
                style={styles.flex1}
              />
            </View>
          </View>
        </Card>
      ) : null}
    </View>
  );
}

function XaiBarItem({
  title,
  valueLabel,
  subLabel,
  percent,
  barColor,
}: {
  title: string;
  valueLabel: string;
  subLabel?: string;
  percent: number;
  barColor: string;
}) {
  const theme = useAppTheme();
  return (
    <View style={styles.xaiItem}>
      <View style={styles.xaiHead}>
        <Text style={[styles.xaiTitle, { color: theme.text }]}>{title}</Text>
        <Text style={[styles.xaiValue, { color: barColor }]}>{valueLabel}</Text>
      </View>
      <View style={[styles.progressTrack, { backgroundColor: theme.bgSubtle }]}>
        <View
          style={[
            styles.progressFill,
            { width: `${percent}%`, backgroundColor: barColor },
          ]}
        />
      </View>
      {subLabel ? (
        <Text style={[styles.xaiSubLabel, { color: theme.textMuted }]}>
          {subLabel}
        </Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  root: {
    gap: SPACING.md,
  },
  flex1: {
    flex: 1,
  },
  metricsGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: SPACING.sm,
  },
  metricTile: {
    width: "48%",
    flexGrow: 1,
    borderWidth: 1,
    borderRadius: RADIUS.md,
    paddingHorizontal: 12,
    paddingVertical: 10,
    gap: 3,
  },
  metricLabel: {
    fontSize: 11.5,
    fontWeight: "600",
  },
  metricValue: {
    fontSize: 15,
    fontWeight: "700",
    letterSpacing: -0.2,
  },
  metaFooter: {
    marginTop: 12,
    paddingTop: 10,
    borderTopWidth: 1,
    flexDirection: "row",
    flexWrap: "wrap",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
  },
  metaFooterItem: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    maxWidth: "100%",
  },
  metaFooterText: {
    fontSize: 12,
    flexShrink: 1,
  },
  metaFooterCode: {
    fontSize: 12,
    fontWeight: "700",
  },
  bannerHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
    marginBottom: 8,
  },
  bannerTitleRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    flex: 1,
  },
  bannerTitle: {
    fontSize: 15,
    fontWeight: "700",
  },
  bannerBody: {
    fontSize: 13,
    lineHeight: 19,
  },
  bypassStatsRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 10,
    marginTop: 8,
  },
  bypassStatText: {
    fontSize: 12,
    fontWeight: "600",
  },
  chipWrap: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
    marginTop: 10,
  },
  chip: {
    borderWidth: 1,
    borderRadius: RADIUS.full,
    paddingHorizontal: 10,
    paddingVertical: 4,
    maxWidth: "100%",
  },
  chipText: {
    fontSize: 12,
    fontWeight: "600",
  },
  infoBanner: {
    paddingVertical: 12,
    paddingHorizontal: 14,
  },
  infoBannerRow: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 10,
  },
  infoBannerTitle: {
    fontSize: 13.5,
    fontWeight: "700",
  },
  infoBannerText: {
    fontSize: 12.5,
    lineHeight: 18,
    marginTop: 2,
  },
  xaiBars: {
    gap: 12,
    marginTop: 10,
  },
  xaiItem: {
    gap: 5,
  },
  xaiHead: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    gap: 8,
  },
  xaiTitle: {
    fontSize: 13,
    fontWeight: "600",
    flex: 1,
  },
  xaiValue: {
    fontSize: 13,
    fontWeight: "700",
  },
  progressTrack: {
    height: 8,
    borderRadius: RADIUS.full,
    overflow: "hidden",
  },
  progressFill: {
    height: "100%",
    borderRadius: RADIUS.full,
  },
  xaiSubLabel: {
    fontSize: 11.5,
  },
  clicheSection: {
    marginTop: 16,
  },
  subHeading: {
    fontSize: 13.5,
    fontWeight: "700",
  },
  bulletSection: {
    marginTop: 16,
    gap: 8,
  },
  bulletRow: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 9,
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
  proBlock: {
    marginTop: 10,
    gap: 10,
  },
  proLabelRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  sectionList: {
    gap: 8,
  },
  sectionRow: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 10,
    gap: 6,
  },
  sectionRowTop: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
    gap: 8,
  },
  sectionHeading: {
    flex: 1,
    fontSize: 13,
    fontWeight: "700",
  },
  sectionPct: {
    fontSize: 13,
    fontWeight: "700",
  },
  sectionMeta: {
    fontSize: 11.5,
  },
  readabilityStrip: {
    marginTop: 12,
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 10,
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 10,
  },
  readabilityCell: {
    width: "47%",
    flexGrow: 1,
    gap: 2,
  },
  readLabel: {
    fontSize: 11,
    fontWeight: "600",
  },
  readVal: {
    fontSize: 13.5,
    fontWeight: "700",
  },
  detailBtn: {
    marginTop: 14,
  },
  distBarTrack: {
    height: 8,
    borderRadius: RADIUS.full,
    borderWidth: 1,
    flexDirection: "row",
    overflow: "hidden",
    marginTop: 8,
  },
  legendRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 12,
    marginTop: 8,
    marginBottom: 12,
  },
  legendItem: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
  },
  legendDot: {
    width: 8,
    height: 8,
    borderRadius: 4,
  },
  legendText: {
    fontSize: 12,
    fontWeight: "500",
  },
  inlineBox: {
    marginTop: 12,
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 12,
  },
  inlineParagraph: {
    fontSize: 14.5,
    lineHeight: 24,
  },
  emptySentenceText: {
    marginTop: 12,
    fontSize: 13,
    textAlign: "center",
  },
  sentenceList: {
    marginTop: 12,
    gap: 8,
  },
  sentenceCard: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 12,
    gap: 8,
  },
  sentenceCardHead: {
    flexDirection: "row",
    justifyContent: "space-between",
    alignItems: "center",
  },
  aiTag: {
    borderWidth: 1,
    borderRadius: RADIUS.sm,
    paddingHorizontal: 8,
    paddingVertical: 3,
  },
  aiTagText: {
    fontSize: 11.5,
    fontWeight: "700",
  },
  sentenceIdx: {
    fontSize: 11.5,
    fontWeight: "600",
  },
  sentenceBody: {
    fontSize: 14,
    lineHeight: 21,
  },
  guestHeader: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 12,
  },
  guestIconBox: {
    width: 38,
    height: 38,
    borderRadius: RADIUS.md,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  guestTitle: {
    fontSize: 15,
    fontWeight: "700",
  },
  guestDesc: {
    fontSize: 13,
    lineHeight: 19,
    marginTop: 4,
  },
  demoErrText: {
    fontSize: 12.5,
    fontWeight: "500",
    marginTop: 10,
  },
  guestBtns: {
    marginTop: 14,
    gap: 8,
  },
  guestDemoRow: {
    flexDirection: "row",
    gap: 8,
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
