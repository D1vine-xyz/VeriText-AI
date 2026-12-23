import React, { useRef, useState } from "react";
import { Linking, Platform, StyleSheet, Text, View } from "react-native";
import { useIsFocused } from "expo-router";
import { useMutation } from "@tanstack/react-query";
import {
  CameraView,
  useCameraPermissions,
  type BarcodeScanningResult,
} from "expo-camera";
import * as Haptics from "expo-haptics";
import {
  Camera,
  Keyboard,
  Pause,
  Play,
  QrCode,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  X,
} from "lucide-react-native";
import { verifyAuditCodeApi } from "../../src/api/verify";
import type { VerifyAuditResponse } from "../../src/api/types";
import {
  AppButton,
  Card,
  Divider,
  ErrorState,
  LoadingBlock,
  ScreenContainer,
  SectionHeader,
  SegmentedControl,
  StatusBadge,
  TextField,
} from "../../src/components/ui/Primitives";
import { RADIUS, SPACING, useAppTheme } from "../../src/theme/theme";
import {
  formatCompactDate,
  formatNumber,
  formatPercent,
  getAuthorshipTierLabel,
  getLanguageLabel,
  stripLeadingSymbols,
} from "../../src/utils/formatters";
import { extractAuditCode } from "../../src/utils/qrParser";

type VerifyMode = "camera" | "manual";

async function triggerSafeHaptic(
  type: Haptics.NotificationFeedbackType
): Promise<void> {
  if (Platform.OS === "web") return;
  try {
    await Haptics.notificationAsync(type);
  } catch {
    // Bỏ qua nếu thiết bị không hỗ trợ haptic
  }
}

export default function VerifyQrScreen() {
  const theme = useAppTheme();
  const isFocused = useIsFocused();

  const [permission, requestPermission] = useCameraPermissions();
  const [mode, setMode] = useState<VerifyMode>(
    Platform.OS === "web" ? "manual" : "camera"
  );
  const [scannerActive, setScannerActive] = useState(true);
  const [manualInput, setManualInput] = useState("");
  const [localHint, setLocalHint] = useState<string | null>(null);
  const [lastScannedCode, setLastScannedCode] = useState<string | null>(null);

  const scanLockRef = useRef(false);
  const lastInvalidScanAtRef = useRef(0);

  const verifyMutation = useMutation<VerifyAuditResponse, Error, string>({
    mutationFn: (code: string) => verifyAuditCodeApi(code),
    onSuccess: (res) => {
      triggerSafeHaptic(
        res.valid
          ? Haptics.NotificationFeedbackType.Success
          : Haptics.NotificationFeedbackType.Warning
      ).catch(() => undefined);
    },
    onError: () => {
      triggerSafeHaptic(Haptics.NotificationFeedbackType.Error).catch(
        () => undefined
      );
    },
  });

  const runVerify = (rawOrCode: string) => {
    setLocalHint(null);
    const extracted = extractAuditCode(rawOrCode);
    const codeToVerify = extracted || rawOrCode.trim().toUpperCase();
    if (!codeToVerify) {
      setLocalHint(
        "Vui lòng nhập mã chứng thực (ví dụ: VT-000532-1D5D9C34) hoặc dán đường dẫn QR."
      );
      return;
    }
    setLastScannedCode(codeToVerify);
    verifyMutation.mutate(codeToVerify);
  };

  const handleBarcodeScanned = (event: BarcodeScanningResult) => {
    if (!scannerActive || scanLockRef.current || verifyMutation.isPending) {
      return;
    }
    const extracted = extractAuditCode(event.data);
    if (!extracted) {
      const now = Date.now();
      if (now - lastInvalidScanAtRef.current > 2000) {
        lastInvalidScanAtRef.current = now;
        setLocalHint(
          "Mã QR vừa quét không chứa mã chứng thực VT-... của VeriText AI."
        );
      }
      return;
    }

    scanLockRef.current = true;
    setScannerActive(false);
    setLocalHint(null);
    setManualInput(extracted);
    setLastScannedCode(extracted);

    triggerSafeHaptic(Haptics.NotificationFeedbackType.Success).catch(
      () => undefined
    );
    verifyMutation.mutate(extracted);
  };

  const handleToggleRescan = () => {
    setLocalHint(null);
    if (scannerActive) {
      setScannerActive(false);
      return;
    }
    scanLockRef.current = false;
    setScannerActive(true);
  };

  const handleModeChange = (nextMode: VerifyMode) => {
    setMode(nextMode);
    setLocalHint(null);
    if (nextMode === "camera") {
      scanLockRef.current = false;
      setScannerActive(true);
    }
  };

  const handleClearManual = () => {
    setManualInput("");
    setLocalHint(null);
    setLastScannedCode(null);
    verifyMutation.reset();
  };

  const result = verifyMutation.data;

  return (
    <ScreenContainer>
      <View style={styles.headerBlock}>
        <View style={styles.titleRow}>
          <QrCode size={22} color={theme.text} />
          <Text style={[styles.screenTitle, { color: theme.text }]}>
            Xác thực Biên bản PDF
          </Text>
        </View>
        <Text style={[styles.screenSubtitle, { color: theme.textSub }]}>
          Quét mã QR hoặc nhập mã chứng thực để đối chiếu chữ ký HMAC-SHA256
          với SQL Server (không cần đăng nhập).
        </Text>
      </View>

      <SegmentedControl<VerifyMode>
        value={mode}
        onChange={handleModeChange}
        options={[
          { value: "camera", label: "Quét Camera QR" },
          { value: "manual", label: "Nhập mã thủ công" },
        ]}
      />

      {mode === "camera" ? (
        <Card>
          <SectionHeader
            title="Camera quét mã QR"
            subtitle="Hướng camera vào mã QR in ở góc cuối Biên bản PDF"
          />

          {Platform.OS === "web" ? (
            <View
              style={[
                styles.fallbackBox,
                { backgroundColor: theme.bgSubtle, borderColor: theme.border },
              ]}
            >
              <Camera size={24} color={theme.textSub} />
              <Text style={[styles.fallbackTitle, { color: theme.text }]}>
                Camera QR hoạt động trên thiết bị di động
              </Text>
              <Text style={[styles.fallbackDesc, { color: theme.textSub }]}>
                Trình duyệt Web không hỗ trợ luồng quét QR trực tiếp ổn định như
                ứng dụng iOS/Android. Hãy chuyển sang Nhập mã thủ công hoặc dán
                URL từ mã QR.
              </Text>
              <AppButton
                label="Chuyển sang Nhập mã thủ công"
                onPress={() => handleModeChange("manual")}
                compact
                icon={<Keyboard size={15} color={theme.primaryText} />}
              />
            </View>
          ) : !permission ? (
            <LoadingBlock message="Đang kiểm tra quyền Camera..." />
          ) : !permission.granted ? (
            <View
              style={[
                styles.fallbackBox,
                { backgroundColor: theme.bgSubtle, borderColor: theme.border },
              ]}
            >
              <Camera size={26} color={theme.textSub} />
              <Text style={[styles.fallbackTitle, { color: theme.text }]}>
                Chưa có quyền sử dụng Camera
              </Text>
              <Text style={[styles.fallbackDesc, { color: theme.textSub }]}>
                VeriText AI cần quyền Camera để đọc mã QR chứng thực trên Biên
                bản PDF.
              </Text>
              <View style={styles.permActions}>
                <AppButton
                  label="Cấp quyền Camera"
                  onPress={() => {
                    requestPermission().catch(() => undefined);
                  }}
                  compact
                />
                {!permission.canAskAgain ? (
                  <AppButton
                    label="Mở Cài đặt hệ thống"
                    variant="outline"
                    compact
                    onPress={() => {
                      Linking.openSettings().catch(() => undefined);
                    }}
                  />
                ) : null}
                <AppButton
                  label="Nhập mã thủ công"
                  variant="secondary"
                  compact
                  onPress={() => handleModeChange("manual")}
                />
              </View>
            </View>
          ) : (
            <View style={styles.scannerSection}>
              <View
                style={[
                  styles.cameraFrameWrap,
                  { borderColor: theme.borderStrong },
                ]}
              >
                {isFocused ? (
                  <CameraView
                    style={styles.cameraView}
                    facing="back"
                    active={isFocused && mode === "camera"}
                    barcodeScannerSettings={{ barcodeTypes: ["qr"] }}
                    onBarcodeScanned={
                      scannerActive ? handleBarcodeScanned : undefined
                    }
                  />
                ) : null}

                {/* Khung ngắm 4 góc */}
                <View style={styles.overlayCenter} pointerEvents="none">
                  <View style={styles.guideSquare}>
                    <View
                      style={[
                        styles.corner,
                        styles.cornerTL,
                        {
                          borderColor: scannerActive
                            ? "#FFFFFF"
                            : theme.success,
                        },
                      ]}
                    />
                    <View
                      style={[
                        styles.corner,
                        styles.cornerTR,
                        {
                          borderColor: scannerActive
                            ? "#FFFFFF"
                            : theme.success,
                        },
                      ]}
                    />
                    <View
                      style={[
                        styles.corner,
                        styles.cornerBL,
                        {
                          borderColor: scannerActive
                            ? "#FFFFFF"
                            : theme.success,
                        },
                      ]}
                    />
                    <View
                      style={[
                        styles.corner,
                        styles.cornerBR,
                        {
                          borderColor: scannerActive
                            ? "#FFFFFF"
                            : theme.success,
                        },
                      ]}
                    />
                  </View>
                </View>

                <View style={styles.cameraBadgeWrap} pointerEvents="none">
                  <View style={styles.cameraStatusPill}>
                    <Text style={styles.cameraStatusText}>
                      {scannerActive
                        ? "Đang tìm mã QR..."
                        : "Đã tạm dừng quét"}
                    </Text>
                  </View>
                </View>
              </View>

              <View style={styles.scannerBtnRow}>
                <AppButton
                  label={scannerActive ? "Tạm dừng quét" : "Quét lại mã QR"}
                  variant={scannerActive ? "outline" : "primary"}
                  compact
                  onPress={handleToggleRescan}
                  icon={
                    scannerActive ? (
                      <Pause size={15} color={theme.text} />
                    ) : (
                      <Play size={15} color={theme.primaryText} />
                    )
                  }
                  style={styles.flex1}
                />
                <AppButton
                  label="Nhập tay"
                  variant="secondary"
                  compact
                  onPress={() => handleModeChange("manual")}
                  icon={<Keyboard size={15} color={theme.secondaryText} />}
                />
              </View>
            </View>
          )}

          {localHint ? (
            <Text style={[styles.hintText, { color: theme.warning }]}>
              {localHint}
            </Text>
          ) : null}
        </Card>
      ) : (
        <Card>
          <SectionHeader
            title="Nhập mã chứng thực thủ công"
            subtitle="Hỗ trợ nhập trực tiếp mã VT-... hoặc dán trọn URL từ mã QR"
          />

          <View style={styles.manualForm}>
            <TextField
              label="Mã chứng thực / URL QR"
              value={manualInput}
              onChangeText={(val) => {
                setManualInput(val);
                if (localHint) setLocalHint(null);
              }}
              placeholder="VT-000532-1D5D9C34"
              autoCapitalize="characters"
              autoCorrect={false}
              returnKeyType="search"
              onSubmitEditing={() => runVerify(manualInput)}
              error={localHint || undefined}
            />

            <View style={styles.manualBtns}>
              <AppButton
                label="Xác thực ngay"
                onPress={() => runVerify(manualInput)}
                loading={verifyMutation.isPending}
                icon={<ShieldCheck size={17} color={theme.primaryText} />}
                style={styles.flex1}
              />
              {manualInput.length > 0 ? (
                <AppButton
                  label="Xóa"
                  variant="outline"
                  onPress={handleClearManual}
                  icon={<X size={16} color={theme.text} />}
                />
              ) : null}
            </View>
          </View>
        </Card>
      )}

      {/* TRẠNG THÁI ĐANG XÁC THỰC */}
      {verifyMutation.isPending ? (
        <LoadingBlock
          message={`Đang đối chiếu chữ ký số cho mã ${lastScannedCode || ""}...`}
        />
      ) : null}

      {/* LỖI MẠNG / SERVER */}
      {verifyMutation.isError ? (
        <ErrorState
          title="Không thể kết nối cổng xác thực"
          message={verifyMutation.error.message}
          onRetry={() => {
            if (lastScannedCode) {
              verifyMutation.mutate(lastScannedCode);
            }
          }}
        />
      ) : null}

      {/* THẺ CHỨNG THỰC KẾT QUẢ */}
      {result ? (
        result.valid && result.certificate ? (
          <Card
            style={{
              borderColor: theme.successBorder,
            }}
          >
            <View
              style={[
                styles.certBanner,
                {
                  backgroundColor: theme.successBg,
                  borderColor: theme.successBorder,
                },
              ]}
            >
              <ShieldCheck size={22} color={theme.success} />
              <View style={styles.flex1}>
                <Text style={[styles.certStatusTitle, { color: theme.success }]}>
                  Chứng thực HMAC-SHA256 hợp lệ
                </Text>
                <Text style={[styles.certStatusSub, { color: theme.textSub }]}>
                  {stripLeadingSymbols(result.message)}
                </Text>
              </View>
            </View>

            <View style={styles.certCodeBar}>
              <StatusBadge label="CHÍNH THỨC" tone="success" />
              <Text style={[styles.certCodeText, { color: theme.text }]} selectable>
                {result.audit_code}
              </Text>
            </View>

            <Divider />

            <View style={styles.certRows}>
              <CertRow label="Tiêu đề tài liệu" value={result.certificate.title || "--"} />
              <CertRow label="Tác giả / Người nộp" value={result.certificate.author_name || "--"} />
              <CertRow
                label="Kết luận AI"
                value={
                  result.certificate.verdict === "AI-generated"
                    ? "Văn bản do AI sinh"
                    : "Văn bản do Con người viết"
                }
              />
              <CertRow
                label="Xác suất AI"
                value={`${formatPercent(result.certificate.ai_probability, 1)} (${stripLeadingSymbols(result.certificate.confidence) || "--"})`}
              />
              <CertRow
                label="Số từ"
                value={`${formatNumber(result.certificate.word_count)} từ`}
              />
              <CertRow
                label="Ngôn ngữ"
                value={getLanguageLabel(result.certificate.language)}
              />
              <CertRow
                label="Phân loại 4 cấp"
                value={getAuthorshipTierLabel(result.certificate.authorship_tier)}
              />
              <CertRow
                label="Kiểm tra Anti-Bypass"
                value={
                  result.certificate.has_bypass_warning
                    ? "Có cảnh báo ký tự né tránh"
                    : "Sạch — Không phát hiện né tránh"
                }
                valueColor={
                  result.certificate.has_bypass_warning
                    ? theme.danger
                    : theme.success
                }
              />
              <CertRow
                label="Thời gian lưu SQL"
                value={formatCompactDate(result.certificate.timestamp)}
              />
              {result.certificate.class_code ? (
                <CertRow
                  label="Lớp học phần"
                  value={result.certificate.class_code}
                />
              ) : null}
              {result.certificate.review_status ? (
                <CertRow
                  label="Phê duyệt Giảng viên"
                  value={[
                    result.certificate.review_status === "approved"
                      ? "Đạt yêu cầu (Đã duyệt)"
                      : result.certificate.review_status === "revise"
                        ? "Cần chỉnh sửa & nộp lại"
                        : result.certificate.review_status === "interview"
                          ? "Mời trao đổi học thuật"
                          : result.certificate.review_status,
                    result.certificate.teacher_grade
                      ? `Điểm: ${result.certificate.teacher_grade}`
                      : "",
                    result.certificate.reviewed_by
                      ? `GV: ${result.certificate.reviewed_by}`
                      : "",
                  ]
                    .filter(Boolean)
                    .join(" • ")}
                  valueColor={
                    result.certificate.review_status === "approved"
                      ? theme.success
                      : theme.warning
                  }
                />
              ) : null}
            </View>

            {mode === "camera" ? (
              <AppButton
                label="Quét mã QR khác"
                variant="outline"
                compact
                icon={<RotateCcw size={15} color={theme.text} />}
                onPress={() => {
                  verifyMutation.reset();
                  scanLockRef.current = false;
                  setScannerActive(true);
                }}
                style={styles.rescanAfterBtn}
              />
            ) : null}
          </Card>
        ) : result.ai_hidden_by_teacher ? (
          <Card
            style={{
              backgroundColor: theme.warningBg,
              borderColor: theme.warningBorder,
            }}
          >
            <View style={styles.forgeryHead}>
              <View
                style={[
                  styles.forgeryIconBox,
                  {
                    backgroundColor: theme.card,
                    borderColor: theme.warningBorder,
                  },
                ]}
              >
                <ShieldAlert size={22} color={theme.warning} />
              </View>
              <View style={styles.flex1}>
                <StatusBadge label="ĐANG TẠM ẨN ĐIỂM AI" tone="warning" />
                <Text style={[styles.forgeryTitle, { color: theme.warning }]}>
                  Biên bản thuộc đợt nộp ẩn công khai AI
                </Text>
              </View>
            </View>

            {result.audit_code ? (
              <Text style={[styles.forgeryCode, { color: theme.text }]} selectable>
                Mã kiểm tra: {result.audit_code}
              </Text>
            ) : null}

            <Text style={[styles.forgeryMsg, { color: theme.text }]}>
              {stripLeadingSymbols(result.message)}
            </Text>

            {mode === "camera" ? (
              <AppButton
                label="Quét lại mã QR"
                variant="outline"
                compact
                icon={<RotateCcw size={15} color={theme.text} />}
                onPress={() => {
                  verifyMutation.reset();
                  scanLockRef.current = false;
                  setScannerActive(true);
                }}
                style={styles.rescanAfterBtn}
              />
            ) : null}
          </Card>
        ) : (
          <Card
            style={{
              backgroundColor: theme.dangerBg,
              borderColor: theme.dangerBorder,
            }}
          >
            <View style={styles.forgeryHead}>
              <View
                style={[
                  styles.forgeryIconBox,
                  {
                    backgroundColor: theme.card,
                    borderColor: theme.dangerBorder,
                  },
                ]}
              >
                <ShieldAlert size={22} color={theme.danger} />
              </View>
              <View style={styles.flex1}>
                <StatusBadge label="KHÔNG HỢP LỆ / CẢNH BÁO GIẢ MẠO" tone="danger" />
                <Text style={[styles.forgeryTitle, { color: theme.danger }]}>
                  Xác thực biên bản thất bại
                </Text>
              </View>
            </View>

            {result.audit_code ? (
              <Text style={[styles.forgeryCode, { color: theme.text }]} selectable>
                Mã kiểm tra: {result.audit_code}
              </Text>
            ) : null}

            <Text style={[styles.forgeryMsg, { color: theme.text }]}>
              {stripLeadingSymbols(result.message)}
            </Text>

            {mode === "camera" ? (
              <AppButton
                label="Quét lại mã QR"
                variant="outline"
                compact
                icon={<RotateCcw size={15} color={theme.text} />}
                onPress={() => {
                  verifyMutation.reset();
                  scanLockRef.current = false;
                  setScannerActive(true);
                }}
                style={styles.rescanAfterBtn}
              />
            ) : null}
          </Card>
        )
      ) : null}
    </ScreenContainer>
  );
}

function CertRow({
  label,
  value,
  valueColor,
}: {
  label: string;
  value: string;
  valueColor?: string;
}) {
  const theme = useAppTheme();
  return (
    <View style={[styles.certRow, { borderBottomColor: theme.border }]}>
      <Text style={[styles.certRowLabel, { color: theme.textMuted }]}>
        {label}
      </Text>
      <Text
        style={[
          styles.certRowVal,
          { color: valueColor || theme.text },
        ]}
        selectable
      >
        {value}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  flex1: {
    flex: 1,
  },
  headerBlock: {
    gap: 4,
  },
  titleRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  screenTitle: {
    fontSize: 21,
    fontWeight: "800",
    letterSpacing: -0.4,
  },
  screenSubtitle: {
    fontSize: 13,
    lineHeight: 19,
  },
  fallbackBox: {
    marginTop: 10,
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 18,
    alignItems: "center",
    gap: 8,
  },
  fallbackTitle: {
    fontSize: 15,
    fontWeight: "700",
    textAlign: "center",
  },
  fallbackDesc: {
    fontSize: 13,
    lineHeight: 19,
    textAlign: "center",
    marginBottom: 4,
  },
  permActions: {
    flexDirection: "row",
    flexWrap: "wrap",
    justifyContent: "center",
    gap: 8,
    marginTop: 4,
  },
  scannerSection: {
    marginTop: 10,
    gap: 12,
  },
  cameraFrameWrap: {
    height: 280,
    borderRadius: RADIUS.lg,
    borderWidth: 1,
    overflow: "hidden",
    backgroundColor: "#0C0E12",
    position: "relative",
  },
  cameraView: {
    position: "absolute",
    top: 0,
    right: 0,
    bottom: 0,
    left: 0,
  },
  overlayCenter: {
    position: "absolute",
    top: 0,
    right: 0,
    bottom: 0,
    left: 0,
    alignItems: "center",
    justifyContent: "center",
  },
  guideSquare: {
    width: 190,
    height: 190,
    position: "relative",
  },
  corner: {
    position: "absolute",
    width: 28,
    height: 28,
  },
  cornerTL: {
    top: 0,
    left: 0,
    borderTopWidth: 3.5,
    borderLeftWidth: 3.5,
    borderTopLeftRadius: 8,
  },
  cornerTR: {
    top: 0,
    right: 0,
    borderTopWidth: 3.5,
    borderRightWidth: 3.5,
    borderTopRightRadius: 8,
  },
  cornerBL: {
    bottom: 0,
    left: 0,
    borderBottomWidth: 3.5,
    borderLeftWidth: 3.5,
    borderBottomLeftRadius: 8,
  },
  cornerBR: {
    bottom: 0,
    right: 0,
    borderBottomWidth: 3.5,
    borderRightWidth: 3.5,
    borderBottomRightRadius: 8,
  },
  cameraBadgeWrap: {
    position: "absolute",
    bottom: 12,
    left: 0,
    right: 0,
    alignItems: "center",
  },
  cameraStatusPill: {
    backgroundColor: "rgba(12, 14, 18, 0.72)",
    borderRadius: RADIUS.full,
    paddingHorizontal: 12,
    paddingVertical: 5,
  },
  cameraStatusText: {
    color: "#FFFFFF",
    fontSize: 12,
    fontWeight: "600",
  },
  scannerBtnRow: {
    flexDirection: "row",
    gap: 8,
  },
  hintText: {
    marginTop: 10,
    fontSize: 12.5,
    fontWeight: "500",
  },
  manualForm: {
    marginTop: 10,
    gap: 12,
  },
  manualBtns: {
    flexDirection: "row",
    gap: 8,
  },
  certBanner: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 12,
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 10,
  },
  certStatusTitle: {
    fontSize: 15,
    fontWeight: "700",
  },
  certStatusSub: {
    fontSize: 12.5,
    lineHeight: 18,
    marginTop: 2,
  },
  certCodeBar: {
    marginTop: 12,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 8,
  },
  certCodeText: {
    fontSize: 14,
    fontWeight: "800",
    letterSpacing: 0.3,
  },
  certRows: {
    gap: 2,
  },
  certRow: {
    paddingVertical: 8,
    borderBottomWidth: StyleSheet.hairlineWidth,
    gap: 2,
  },
  certRowLabel: {
    fontSize: 11.5,
    fontWeight: "600",
  },
  certRowVal: {
    fontSize: 13.5,
    fontWeight: "600",
  },
  rescanAfterBtn: {
    marginTop: 14,
  },
  forgeryHead: {
    flexDirection: "row",
    alignItems: "center",
    gap: 12,
  },
  forgeryIconBox: {
    width: 44,
    height: 44,
    borderRadius: RADIUS.md,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  forgeryTitle: {
    fontSize: 16,
    fontWeight: "800",
    marginTop: 6,
  },
  forgeryCode: {
    marginTop: 12,
    fontSize: 13,
    fontWeight: "700",
  },
  forgeryMsg: {
    marginTop: 6,
    fontSize: 13.5,
    lineHeight: 20,
  },
});
