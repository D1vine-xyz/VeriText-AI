import React, { useEffect, useRef, useState } from "react";
import {
  Image as RNImage,
  Modal,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { useRouter, type Href } from "expo-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import * as DocumentPicker from "expo-document-picker";
import * as Haptics from "expo-haptics";
import { ImageManipulator, SaveFormat } from "expo-image-manipulator";
import * as ImagePicker from "expo-image-picker";
import {
  Camera,
  Check,
  FileText,
  FileUp,
  Image as ImageIcon,
  ScanLine,
  Send,
  Server,
  Sparkles,
  UserCheck,
  X,
} from "lucide-react-native";
import { pingHealth } from "../../src/api/client";
import {
  fetchOpenAssignmentsForSubmitApi,
  submitAssignmentTextOrScanApi,
  type OpenAssignmentOption,
} from "../../src/api/courses";
import { detectTextWebApi, detectUploadFileApi } from "../../src/api/detect";
import type { DetectFullResponse, StrictnessPreset } from "../../src/api/types";
import { ScanResultView } from "../../src/components/scan/ScanResultView";
import {
  AppButton,
  Card,
  ErrorState,
  PresetChipPicker,
  ScreenContainer,
} from "../../src/components/ui/Primitives";
import {
  getPresetMeta,
  getPresetThreshold,
  normalizePreset,
} from "../../src/constants/presets";
import { useAuthStore } from "../../src/stores/authStore";
import { useSettingsStore } from "../../src/stores/settingsStore";
import { RADIUS, SPACING, useAppTheme } from "../../src/theme/theme";
import { countWords, formatNumber } from "../../src/utils/formatters";

type LanguageOption = "auto" | "vi" | "en";

interface SelectedAttachment {
  uri: string;
  name: string;
  mimeType: string;
  sizeBytes?: number;
  webFile?: File;
  kind: "image" | "document";
}

const SAMPLE_TEXTS: { label: string; preset: StrictnessPreset; text: string }[] = [
  {
    label: "Nghiên cứu KH (AI · 30%)",
    preset: "strict",
    text:
      "Trong bối cảnh chuyển đổi số mạnh mẽ hiện nay, trí tuệ nhân tạo đóng vai trò then chốt trong việc tối ưu hóa quy trình giảng dạy và nghiên cứu khoa học tại các trường đại học. Thứ nhất, các hệ thống học máy hiện đại giúp cá nhân hóa lộ trình học tập cho từng sinh viên dựa trên dữ liệu hành vi. Thứ hai, việc tự động hóa phân tích học liệu giúp giảng viên tiết kiệm đáng kể thời gian hành chính. Tóm lại, tích hợp công nghệ AI một cách có trách nhiệm sẽ nâng cao toàn diện chất lượng giáo dục đại học trong kỷ nguyên mới.",
  },
  {
    label: "Văn học kinh điển — Vũ Trọng Phụng (65%)",
    preset: "literature",
    text:
      "Đúng 6 giờ. Một hồi còi... Mười toa tàu lù lù đến sân ga, nhả ra độ mười hành khách. Có người gọi vợ, gọi con, mặc cả xe om sòm, có người bị phu xe túm bâu lấy mà chỉ biết kêu rối rít: \"Không, không !...\" Bỗng có một giọng dõng dạc, to hơn hết, nổi lên trong đám khách ồn ào: - Chúng mày, thằng nào biết, mau kéo tao đến phố Tiền An nhà cụ... - Đây rồi ! - Phải, đích người này rồi. Áo gấm trong, áo sa tanh ngoài, giày ban 3, tay có cầm máy ảnh. Răng vàng hé lộ mỗi khi cười lệch miệng, kính đồi mồi nằm trên sống mũi dọc dừa nghiêm trang. Mặt láu lỉnh ra phết ăn người. Ba chúng tôi bắt tay nhau. Anh Vân pha trò mà giới thiệu: - Đây là chú nó... còn ngài này... \"ân nhân\" của tôi !",
  },
  {
    label: "Tiểu luận tự viết (Người · 50%)",
    preset: "balanced",
    text:
      "Chiều thứ sáu tuần trước, cả nhóm mình ngồi ở góc thư viện tầng ba để sửa lại phần thực nghiệm cho kịp hạn nộp sáng thứ hai. Lúc chạy lại bộ kiểm thử trên dữ liệu tiếng Việt, tụi mình mới phát hiện vài đoạn trích từ PDF bị dính ký tự xuống dòng lộn xộn nên điểm số lệch hẳn đi. Sau hai tiếng lọc tay từng mẫu và viết thêm hàm chuẩn hóa dấu câu, kết quả cuối cùng mới khớp được với bảng log của tuần trước.",
  },
  {
    label: "Bài luận Tiếng Anh (AI · 40%)",
    preset: "academic_essay",
    text:
      "Furthermore, the rapid integration of large language models into academic workflows has fundamentally reshaped how students synthesize complex literature and construct formal arguments. Consequently, universities must establish transparent evaluation frameworks that balance technological innovation with rigorous standards of scholarly integrity. Ultimately, combining statistical stylometry with contextual transformer representations provides a reliable foundation for verifying authorship across diverse educational domains.",
  },
];

function formatFileSize(bytes?: number): string {
  if (!bytes || bytes <= 0) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

async function triggerSafeHaptic(
  type: Haptics.NotificationFeedbackType
): Promise<void> {
  if (Platform.OS === "web") return;
  try {
    await Haptics.notificationAsync(type);
  } catch {
    // Bỏ qua trên thiết bị không hỗ trợ haptic
  }
}

async function compressImageForOcr(
  uri: string,
  originalWidth: number,
  fallbackName: string,
  fallbackMime: string,
  fallbackWebFile?: File
): Promise<SelectedAttachment> {
  const cleanName =
    fallbackName.replace(/\.[^.]+$/, "") + ".jpg";

  const context = ImageManipulator.manipulate(uri);
  let rendered: Awaited<ReturnType<typeof context.renderAsync>> | null = null;
  try {
    if (originalWidth > 1600) {
      context.resize({ width: 1600 });
    }
    rendered = await context.renderAsync();
    const saved = await rendered.saveAsync({
      compress: 0.85,
      format: SaveFormat.JPEG,
    });
    return {
      uri: saved.uri,
      name: cleanName,
      mimeType: "image/jpeg",
      kind: "image",
    };
  } catch {
    return {
      uri,
      name: fallbackName,
      mimeType: fallbackMime || "image/jpeg",
      webFile: fallbackWebFile,
      kind: "image",
    };
  } finally {
    try {
      context.release();
    } catch {
      // Bỏ qua
    }
    try {
      rendered?.release();
    } catch {
      // Bỏ qua
    }
  }
}

export default function ScanScreen() {
  const theme = useAppTheme();
  const router = useRouter();
  const queryClient = useQueryClient();

  const user = useAuthStore((s) => s.user);
  const token = useAuthStore((s) => s.token);
  const serverBaseUrl = useSettingsStore((s) => s.serverBaseUrl);

  const [text, setText] = useState("");
  const [attachment, setAttachment] = useState<SelectedAttachment | null>(null);
  const [preset, setPreset] = useState<StrictnessPreset>("balanced");
  const [filterQuotes, setFilterQuotes] = useState(false);
  const [filterReferences, setFilterReferences] = useState(true);
  const [language, setLanguage] = useState<LanguageOption>("auto");
  const [sampleIndex, setSampleIndex] = useState(0);
  const [localError, setLocalError] = useState<string | null>(null);
  const [ocrFilledNote, setOcrFilledNote] = useState<string | null>(null);
  const [scanResult, setScanResult] = useState<DetectFullResponse | null>(null);

  // Quick submit self-check -> assignment (Student)
  const [submitModalOpen, setSubmitModalOpen] = useState(false);
  const [openAssigns, setOpenAssigns] = useState<OpenAssignmentOption[]>([]);
  const [loadingAssigns, setLoadingAssigns] = useState(false);
  const [quickSubmitErr, setQuickSubmitErr] = useState<string | null>(null);
  const [quickSubmittingId, setQuickSubmittingId] = useState<number | null>(null);

  const openQuickSubmitModal = async () => {
    setSubmitModalOpen(true);
    setLoadingAssigns(true);
    setQuickSubmitErr(null);
    try {
      const res = await fetchOpenAssignmentsForSubmitApi();
      setOpenAssigns(res.assignments || []);
    } catch (err: unknown) {
      setQuickSubmitErr(
        err instanceof Error ? err.message : "Không thể tải danh sách đợt bài tập."
      );
    } finally {
      setLoadingAssigns(false);
    }
  };

  const handleConfirmQuickSubmit = async (aid: number) => {
    if (!scanResult?.scan_id) return;
    setQuickSubmittingId(aid);
    setQuickSubmitErr(null);
    try {
      await submitAssignmentTextOrScanApi(aid, {
        source_scan_id: scanResult.scan_id,
      });
      setSubmitModalOpen(false);
      queryClient.invalidateQueries({ queryKey: ["drive-assignment", aid] }).catch(() => undefined);
      queryClient.invalidateQueries({ queryKey: ["drive-courses"] }).catch(() => undefined);
      queryClient.invalidateQueries({ queryKey: ["drive-course-detail"] }).catch(() => undefined);
      queryClient.invalidateQueries({ queryKey: ["notifications-summary"] }).catch(() => undefined);
      queryClient.invalidateQueries({ queryKey: ["history"] }).catch(() => undefined);
      queryClient.invalidateQueries({ queryKey: ["stats"] }).catch(() => undefined);
      router.push(`/assignment/${aid}` as Href);
    } catch (err: unknown) {
      setQuickSubmitErr(
        err instanceof Error ? err.message : "Không thể chuyển nộp bản này."
      );
    } finally {
      setQuickSubmittingId(null);
    }
  };

  const presetSyncedRef = useRef(false);
  const prevUserIdRef = useRef<number | null>(user?.id ?? null);

  useEffect(() => {
    const nextUid = user?.id ?? null;
    if (prevUserIdRef.current !== null && prevUserIdRef.current !== nextUid) {
      // Đăng xuất hoặc đổi tài khoản -> xóa kết quả phiên trước chống rò rỉ dữ liệu & scan_id cũ
      setScanResult(null);
      setAttachment(null);
      setText("");
      setOcrFilledNote(null);
      setLocalError(null);
      setSubmitModalOpen(false);
    }
    prevUserIdRef.current = nextUid;
    if (user?.default_preset && !presetSyncedRef.current) {
      setPreset(normalizePreset(user.default_preset));
      presetSyncedRef.current = true;
    }
    if (!user) {
      presetSyncedRef.current = false;
    }
  }, [user]);

  const healthQuery = useQuery({
    queryKey: ["health", serverBaseUrl],
    queryFn: () => pingHealth(),
    retry: false,
    staleTime: 30000,
  });

  const scanMutation = useMutation({
    mutationFn: async (mode: "text" | "upload") => {
      const threshold = getPresetThreshold(preset);
      const langParam = language === "auto" ? null : language;

      if (mode === "upload" && attachment) {
        return detectUploadFileApi({
          uri: attachment.uri,
          name: attachment.name,
          mimeType: attachment.mimeType,
          webFile: attachment.webFile,
          threshold,
          strictness_preset: preset,
          filter_quotes: filterQuotes,
          filter_references: filterReferences,
          language: langParam,
        });
      }

      return detectTextWebApi({
        text: text.trim(),
        threshold,
        strictness_preset: preset,
        filter_quotes: filterQuotes,
        filter_references: filterReferences,
        language: langParam,
      });
    },
    onSuccess: (res, mode) => {
      setLocalError(null);
      setScanResult(res);
      if (mode === "upload" && res.extracted_text && res.extracted_text.trim()) {
        setText(res.extracted_text.trim());
        setAttachment(null);
        setOcrFilledNote(
          `Đã trích xuất văn bản từ ${res.filename || "tệp đính kèm"} vào ô nhập liệu.`
        );
      } else {
        setOcrFilledNote(null);
      }

      if (user && token) {
        queryClient
          .invalidateQueries({ queryKey: ["history"] })
          .catch(() => undefined);
        queryClient
          .invalidateQueries({ queryKey: ["stats"] })
          .catch(() => undefined);
      }

      triggerSafeHaptic(Haptics.NotificationFeedbackType.Success).catch(
        () => undefined
      );
    },
    onError: () => {
      triggerSafeHaptic(Haptics.NotificationFeedbackType.Error).catch(
        () => undefined
      );
    },
  });

  const handleCameraOcr = async () => {
    setLocalError(null);
    setOcrFilledNote(null);
    try {
      if (Platform.OS !== "web") {
        const perm = await ImagePicker.requestCameraPermissionsAsync();
        if (!perm.granted) {
          setLocalError(
            "Ứng dụng cần quyền Camera để chụp ảnh tài liệu OCR. Hãy cấp quyền trong Cài đặt."
          );
          return;
        }
      }
      const res = await ImagePicker.launchCameraAsync({
        mediaTypes: ["images"],
        quality: 0.9,
      });
      if (res.canceled || !res.assets || res.assets.length === 0) return;
      const asset = res.assets[0];
      const prepared = await compressImageForOcr(
        asset.uri,
        asset.width || 0,
        asset.fileName || `ocr_camera_${Date.now()}.jpg`,
        asset.mimeType || "image/jpeg",
        asset.file
      );
      setAttachment(prepared);
    } catch (err: unknown) {
      const msg =
        err instanceof Error
          ? err.message
          : "Không thể mở Camera trên thiết bị này. Hãy thử Thư viện ảnh hoặc Chọn tệp.";
      setLocalError(msg);
    }
  };

  const handleGalleryPick = async () => {
    setLocalError(null);
    setOcrFilledNote(null);
    try {
      if (Platform.OS !== "web") {
        const perm = await ImagePicker.requestMediaLibraryPermissionsAsync();
        if (!perm.granted) {
          setLocalError(
            "Ứng dụng cần quyền truy cập Thư viện ảnh để chọn ảnh bài viết OCR."
          );
          return;
        }
      }
      const res = await ImagePicker.launchImageLibraryAsync({
        mediaTypes: ["images"],
        quality: 0.9,
      });
      if (res.canceled || !res.assets || res.assets.length === 0) return;
      const asset = res.assets[0];
      const prepared = await compressImageForOcr(
        asset.uri,
        asset.width || 0,
        asset.fileName || `ocr_gallery_${Date.now()}.jpg`,
        asset.mimeType || "image/jpeg",
        asset.file
      );
      setAttachment(prepared);
    } catch (err: unknown) {
      const msg =
        err instanceof Error
          ? err.message
          : "Không thể chọn ảnh từ thư viện.";
      setLocalError(msg);
    }
  };

  const handleDocumentPick = async () => {
    setLocalError(null);
    setOcrFilledNote(null);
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

      if (mime.startsWith("image/")) {
        const prepared = await compressImageForOcr(
          asset.uri,
          0,
          asset.name || `ocr_image_${Date.now()}.jpg`,
          mime,
          asset.file
        );
        setAttachment({
          ...prepared,
          sizeBytes: asset.size,
        });
        return;
      }

      setAttachment({
        uri: asset.uri,
        name: asset.name || "tai-lieu",
        mimeType: mime,
        sizeBytes: asset.size,
        webFile: asset.file,
        kind: "document",
      });
    } catch (err: unknown) {
      const msg =
        err instanceof Error ? err.message : "Không thể mở trình chọn tệp.";
      setLocalError(msg);
    }
  };

  const handleFillSample = () => {
    const chosen = SAMPLE_TEXTS[sampleIndex % SAMPLE_TEXTS.length];
    const meta = getPresetMeta(chosen.preset);
    setSampleIndex((prev) => prev + 1);
    setPreset(meta.key);
    setFilterQuotes(meta.recommendedFilterQuotes);
    setFilterReferences(meta.recommendedFilterReferences);
    setAttachment(null);
    setLocalError(null);
    setOcrFilledNote(`Đã nạp ${chosen.label}. Nhấn Scan để kiểm tra ngay.`);
    setText(chosen.text);
  };

  const handleClear = () => {
    setText("");
    setAttachment(null);
    setLocalError(null);
    setOcrFilledNote(null);
    setScanResult(null);
    scanMutation.reset();
  };

  const handleRunScan = () => {
    setLocalError(null);
    if (attachment) {
      scanMutation.mutate("upload");
      return;
    }
    const clean = text.trim();
    if (clean.length < 5 || countWords(clean) < 3) {
      setLocalError(
        "Vui lòng nhập ít nhất 3 từ (tối thiểu 5 ký tự) hoặc chọn ảnh/tệp tài liệu để quét."
      );
      return;
    }
    scanMutation.mutate("text");
  };

  const wordCount = countWords(text);
  const charCount = text.length;

  const isServerOnline = Boolean(healthQuery.data?.ready);
  const isServerChecking = healthQuery.isLoading;
  const serverDotColor = isServerOnline
    ? theme.success
    : isServerChecking
      ? theme.warning
      : theme.danger;
  const serverLabel = isServerOnline
    ? "Server Online"
    : isServerChecking
      ? "Đang kết nối"
      : "Ngoại tuyến";

  const roleText = user
    ? user.role === "teacher"
      ? "Giảng viên"
      : user.role === "admin"
        ? "Quản trị"
        : "Sinh viên"
    : "Khách · Đăng nhập";

  const activeErrorMessage =
    localError ||
    (scanMutation.error instanceof Error ? scanMutation.error.message : null);

  return (
    <ScreenContainer>
      {/* HEADER */}
      <View style={styles.header}>
        <View style={styles.brandBlock}>
          <Text style={[styles.brandTitle, { color: theme.text }]}>
            VeriText AI
          </Text>
          <Text style={[styles.brandSub, { color: theme.textSub }]}>
            Kiểm định văn bản Song ngữ Anh - Việt
          </Text>
        </View>

        <View style={styles.pillRow}>
          <Pressable
            onPress={() => router.push("/account")}
            style={({ pressed }) => [
              styles.headerPill,
              {
                backgroundColor: theme.card,
                borderColor: theme.border,
                opacity: pressed ? 0.8 : 1,
              },
            ]}
          >
            <View
              style={[styles.statusDot, { backgroundColor: serverDotColor }]}
            />
            <Server size={13} color={theme.textSub} />
            <Text style={[styles.headerPillText, { color: theme.textSub }]}>
              {serverLabel}
            </Text>
          </Pressable>

          <Pressable
            onPress={() => router.push(user ? "/account" : "/auth")}
            style={({ pressed }) => [
              styles.headerPill,
              {
                backgroundColor: user ? theme.secondaryBg : theme.primaryBg,
                borderColor: user ? theme.border : theme.primaryBg,
                opacity: pressed ? 0.85 : 1,
              },
            ]}
          >
            <UserCheck
              size={13}
              color={user ? theme.text : theme.primaryText}
            />
            <Text
              style={[
                styles.headerPillText,
                { color: user ? theme.text : theme.primaryText },
              ]}
              numberOfLines={1}
            >
              {roleText}
            </Text>
          </Pressable>
        </View>
      </View>

      {/* INPUT CARD */}
      <Card>
        <View style={styles.inputTopBar}>
          <Text style={[styles.inputLabel, { color: theme.text }]}>
            Nội dung kiểm tra
          </Text>
          <View style={styles.countActionRow}>
            <Text style={[styles.countText, { color: theme.textMuted }]}>
              {formatNumber(wordCount)} từ · {formatNumber(charCount)} ký tự
            </Text>
            {text.length > 0 || attachment ? (
              <Pressable
                onPress={handleClear}
                hitSlop={8}
                style={styles.clearBtn}
              >
                <X size={14} color={theme.danger} />
                <Text style={[styles.clearText, { color: theme.danger }]}>
                  Xóa
                </Text>
              </Pressable>
            ) : null}
          </View>
        </View>

        <TextInput
          value={text}
          onChangeText={(val) => {
            setText(val);
            if (localError) setLocalError(null);
          }}
          multiline
          placeholder="Dán văn bản Tiếng Việt hoặc Tiếng Anh, hoặc chụp ảnh / chọn tệp bên dưới..."
          placeholderTextColor={theme.textMuted}
          style={[
            styles.textArea,
            {
              backgroundColor: theme.bgSubtle,
              borderColor: theme.border,
              color: theme.text,
            },
          ]}
        />

        {ocrFilledNote ? (
          <Text style={[styles.helperNote, { color: theme.info }]}>
            {ocrFilledNote}
          </Text>
        ) : null}

        {/* ACTION ROW: >=44PT TOUCH TARGETS */}
        <View style={styles.actionGrid}>
          <Pressable
            onPress={handleCameraOcr}
            disabled={scanMutation.isPending}
            style={({ pressed }) => [
              styles.actionBtn,
              {
                backgroundColor: theme.bgSubtle,
                borderColor: theme.border,
                opacity: scanMutation.isPending ? 0.5 : pressed ? 0.8 : 1,
              },
            ]}
          >
            <Camera size={17} color={theme.text} />
            <Text style={[styles.actionBtnText, { color: theme.text }]}>
              Chụp ảnh OCR
            </Text>
          </Pressable>

          <Pressable
            onPress={handleGalleryPick}
            disabled={scanMutation.isPending}
            style={({ pressed }) => [
              styles.actionBtn,
              {
                backgroundColor: theme.bgSubtle,
                borderColor: theme.border,
                opacity: scanMutation.isPending ? 0.5 : pressed ? 0.8 : 1,
              },
            ]}
          >
            <ImageIcon size={17} color={theme.text} />
            <Text style={[styles.actionBtnText, { color: theme.text }]}>
              Thư viện ảnh
            </Text>
          </Pressable>

          <Pressable
            onPress={handleDocumentPick}
            disabled={scanMutation.isPending}
            style={({ pressed }) => [
              styles.actionBtn,
              {
                backgroundColor: theme.bgSubtle,
                borderColor: theme.border,
                opacity: scanMutation.isPending ? 0.5 : pressed ? 0.8 : 1,
              },
            ]}
          >
            <FileUp size={17} color={theme.text} />
            <Text style={[styles.actionBtnText, { color: theme.text }]}>
              Chọn tệp
            </Text>
          </Pressable>

          <Pressable
            onPress={handleFillSample}
            disabled={scanMutation.isPending}
            style={({ pressed }) => [
              styles.actionBtn,
              {
                backgroundColor: theme.bgSubtle,
                borderColor: theme.border,
                opacity: scanMutation.isPending ? 0.5 : pressed ? 0.8 : 1,
              },
            ]}
          >
            <Sparkles size={17} color={theme.text} />
            <Text style={[styles.actionBtnText, { color: theme.text }]}>
              Mẫu thử
            </Text>
          </Pressable>
        </View>

        {/* SELECTED ATTACHMENT PREVIEW */}
        {attachment ? (
          <View
            style={[
              styles.attachmentBar,
              {
                backgroundColor: theme.infoBg,
                borderColor: theme.infoBorder,
              },
            ]}
          >
            {attachment.kind === "image" ? (
              <RNImage
                source={{ uri: attachment.uri }}
                style={[
                  styles.thumbPreview,
                  { borderColor: theme.infoBorder },
                ]}
              />
            ) : (
              <View
                style={[
                  styles.docIconBox,
                  {
                    backgroundColor: theme.card,
                    borderColor: theme.infoBorder,
                  },
                ]}
              >
                <FileText size={18} color={theme.info} />
              </View>
            )}
            <View style={styles.flex1}>
              <Text
                style={[styles.attachName, { color: theme.text }]}
                numberOfLines={1}
              >
                {attachment.name}
              </Text>
              <Text style={[styles.attachMeta, { color: theme.textSub }]}>
                {attachment.kind === "image"
                  ? "Ảnh OCR (đã nén tối đa 1600px)"
                  : "Tệp tài liệu"}
                {attachment.sizeBytes
                  ? ` · ${formatFileSize(attachment.sizeBytes)}`
                  : ""}
              </Text>
            </View>
            <Pressable
              onPress={() => setAttachment(null)}
              accessibilityLabel="Gỡ tệp đính kèm"
              style={styles.removeAttachBtn}
            >
              <X size={18} color={theme.danger} />
            </Pressable>
          </View>
        ) : null}

        {/* TEXT-GENRE AI CHECK PRESET */}
        <View style={styles.configBlock}>
          <Text style={[styles.configTitle, { color: theme.textSub }]}>
            Thể loại văn bản kiểm tra AI
          </Text>
          <PresetChipPicker
            value={preset}
            onChange={(nextPreset) => {
              const meta = getPresetMeta(nextPreset);
              setPreset(meta.key);
              setFilterQuotes(meta.recommendedFilterQuotes);
              setFilterReferences(meta.recommendedFilterReferences);
            }}
          />
        </View>

        {/* TOGGLES & LANGUAGE */}
        <View style={styles.configBlock}>
          <Text style={[styles.configTitle, { color: theme.textSub }]}>
            Bộ lọc & Ngôn ngữ
          </Text>
          <View style={styles.toggleRow}>
            <TogglePill
              label='Bỏ trích dẫn "..."'
              active={filterQuotes}
              onPress={() => setFilterQuotes((v) => !v)}
            />
            <TogglePill
              label="Bỏ Tài liệu tham khảo"
              active={filterReferences}
              onPress={() => setFilterReferences((v) => !v)}
            />
          </View>

          <View style={styles.langRow}>
            {(
              [
                { value: "auto", label: "Tự động" },
                { value: "vi", label: "Tiếng Việt" },
                { value: "en", label: "Tiếng Anh" },
              ] as const
            ).map((opt) => {
              const active = language === opt.value;
              return (
                <Pressable
                  key={opt.value}
                  onPress={() => setLanguage(opt.value)}
                  style={[
                    styles.langPill,
                    {
                      backgroundColor: active
                        ? theme.primaryBg
                        : theme.bgSubtle,
                      borderColor: active ? theme.primaryBg : theme.border,
                    },
                  ]}
                >
                  <Text
                    style={[
                      styles.langPillText,
                      { color: active ? theme.primaryText : theme.textSub },
                    ]}
                  >
                    {opt.label}
                  </Text>
                </Pressable>
              );
            })}
          </View>
        </View>

        <AppButton
          label={
            scanMutation.isPending
              ? "Đang quét Anti-Bypass, OCR & Suy luận AI..."
              : "Scan — Kiểm tra nội dung AI"
          }
          onPress={handleRunScan}
          loading={scanMutation.isPending}
          icon={
            <ScanLine size={18} color={theme.primaryText} />
          }
          style={styles.scanBtn}
        />
      </Card>

      {/* ERROR BANNER */}
      {activeErrorMessage ? (
        <ErrorState
          title="Không thể hoàn tất kiểm tra"
          message={activeErrorMessage}
          onRetry={handleRunScan}
        />
      ) : null}

      {/* DIRECT SUBMIT BRIDGE (STUDENT SELF-CHECK -> ASSIGNMENT) */}
      {scanResult && scanResult.scan_id && user?.role === "student" ? (
        <Card>
          <View style={styles.quickSubmitBar}>
            <View style={styles.flex1}>
              <Text style={[styles.attachName, { color: theme.text }]}>
                Hài lòng với bản tự kiểm tra này?
              </Text>
              <Text style={[styles.attachMeta, { color: theme.textSub }]}>
                Chuyển nộp thẳng vào đợt bài tập đang mở, không cần chọn lại tệp.
              </Text>
            </View>
            <AppButton
              label="Nộp vào bài tập"
              compact
              icon={<Send size={14} color={theme.primaryText} />}
              onPress={openQuickSubmitModal}
            />
          </View>
        </Card>
      ) : null}

      {/* SCAN RESULT */}
      {scanResult ? <ScanResultView data={scanResult} /> : null}

      <Modal
        visible={submitModalOpen}
        transparent
        animationType="fade"
        onRequestClose={() => setSubmitModalOpen(false)}
      >
        <View style={styles.qsModalOverlay}>
          <View
            style={[
              styles.qsModalCard,
              { backgroundColor: theme.card, borderColor: theme.border },
            ]}
          >
            <View style={styles.inputTopBar}>
              <Text style={[styles.inputLabel, { color: theme.text }]}>
                Chọn đợt bài tập để nộp thẳng
              </Text>
              <Pressable onPress={() => setSubmitModalOpen(false)} hitSlop={8}>
                <X size={20} color={theme.textSub} />
              </Pressable>
            </View>
            {quickSubmitErr ? (
              <Text style={{ color: theme.danger, fontSize: 12.5, fontWeight: "600" }}>
                {quickSubmitErr}
              </Text>
            ) : null}
            {loadingAssigns ? (
              <Text style={{ color: theme.textSub, fontSize: 13 }}>
                Đang tải đợt bài tập đang mở...
              </Text>
            ) : openAssigns.length === 0 ? (
              <Text style={{ color: theme.textSub, fontSize: 13 }}>
                Chưa có đợt bài tập nào đang mở. Hãy sang tab Lớp học để nhập mã mời lớp trước.
              </Text>
            ) : (
              <ScrollView style={{ maxHeight: 320 }}>
                {openAssigns.map((a) => (
                  <Pressable
                    key={a.id}
                    disabled={quickSubmittingId !== null}
                    onPress={() => handleConfirmQuickSubmit(a.id)}
                    style={({ pressed }) => [
                      styles.qsOptionRow,
                      {
                        backgroundColor: theme.bgSubtle,
                        borderColor: theme.border,
                        opacity: pressed ? 0.8 : 1,
                      },
                    ]}
                  >
                    <View style={styles.flex1}>
                      <Text style={[styles.attachName, { color: theme.text }]}>
                        [{a.course_code}] {a.title}
                      </Text>
                      <Text style={[styles.attachMeta, { color: theme.textSub }]}>
                        {a.latest_version > 0
                          ? `Nộp lại phiên bản v${a.next_version}`
                          : "Nộp mới phiên bản v1"}{" "}
                        • Hạn: {a.due_at || "Không giới hạn"}
                      </Text>
                    </View>
                    <Text style={{ color: theme.text, fontWeight: "700", fontSize: 12 }}>
                      {quickSubmittingId === a.id ? "Đang nộp..." : "Nộp →"}
                    </Text>
                  </Pressable>
                ))}
              </ScrollView>
            )}
          </View>
        </View>
      </Modal>
    </ScreenContainer>
  );
}

function TogglePill({
  label,
  active,
  onPress,
}: {
  label: string;
  active: boolean;
  onPress: () => void;
}) {
  const theme = useAppTheme();
  return (
    <Pressable
      onPress={onPress}
      style={[
        styles.togglePill,
        {
          backgroundColor: active ? theme.infoBg : theme.bgSubtle,
          borderColor: active ? theme.infoBorder : theme.border,
        },
      ]}
    >
      {active ? <Check size={13} color={theme.info} /> : null}
      <Text
        style={[
          styles.togglePillText,
          { color: active ? theme.info : theme.textSub },
        ]}
      >
        {label}
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  flex1: {
    flex: 1,
  },
  header: {
    gap: 10,
  },
  brandBlock: {
    gap: 2,
  },
  brandTitle: {
    fontSize: 22,
    fontWeight: "800",
    letterSpacing: -0.5,
  },
  brandSub: {
    fontSize: 13,
  },
  pillRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
  },
  headerPill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    borderWidth: 1,
    borderRadius: RADIUS.full,
    paddingHorizontal: 11,
    paddingVertical: 6,
    minHeight: 34,
  },
  statusDot: {
    width: 7,
    height: 7,
    borderRadius: 4,
  },
  headerPillText: {
    fontSize: 12,
    fontWeight: "600",
  },
  inputTopBar: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    marginBottom: 8,
    gap: 8,
  },
  inputLabel: {
    fontSize: 14,
    fontWeight: "700",
  },
  countActionRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  },
  countText: {
    fontSize: 12,
    fontWeight: "500",
  },
  clearBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 3,
    paddingVertical: 2,
    paddingHorizontal: 4,
  },
  clearText: {
    fontSize: 12,
    fontWeight: "700",
  },
  textArea: {
    minHeight: 132,
    maxHeight: 240,
    borderWidth: 1,
    borderRadius: RADIUS.md,
    paddingHorizontal: 14,
    paddingVertical: 12,
    fontSize: 14.5,
    lineHeight: 21,
    textAlignVertical: "top",
  },
  helperNote: {
    fontSize: 12,
    fontWeight: "500",
    marginTop: 8,
  },
  actionGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
    marginTop: 12,
  },
  actionBtn: {
    width: "48.5%",
    flexGrow: 1,
    minHeight: 46,
    borderWidth: 1,
    borderRadius: RADIUS.md,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
    paddingHorizontal: 10,
  },
  actionBtnText: {
    fontSize: 13,
    fontWeight: "600",
  },
  attachmentBar: {
    marginTop: 12,
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 10,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  },
  thumbPreview: {
    width: 44,
    height: 44,
    borderRadius: RADIUS.sm,
    borderWidth: 1,
  },
  docIconBox: {
    width: 44,
    height: 44,
    borderRadius: RADIUS.sm,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  attachName: {
    fontSize: 13.5,
    fontWeight: "700",
  },
  attachMeta: {
    fontSize: 12,
    marginTop: 2,
  },
  removeAttachBtn: {
    width: 44,
    height: 44,
    alignItems: "center",
    justifyContent: "center",
  },
  configBlock: {
    marginTop: 14,
    gap: 8,
  },
  configTitle: {
    fontSize: 12.5,
    fontWeight: "600",
  },
  toggleRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 8,
  },
  togglePill: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
    borderWidth: 1,
    borderRadius: RADIUS.full,
    paddingHorizontal: 12,
    paddingVertical: 8,
    minHeight: 36,
  },
  togglePillText: {
    fontSize: 12.5,
    fontWeight: "600",
  },
  langRow: {
    flexDirection: "row",
    gap: 8,
  },
  langPill: {
    flex: 1,
    borderWidth: 1,
    borderRadius: RADIUS.md,
    minHeight: 36,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 8,
  },
  langPillText: {
    fontSize: 12.5,
    fontWeight: "600",
  },
  scanBtn: {
    marginTop: 16,
  },
  quickSubmitBar: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  },
  qsModalOverlay: {
    flex: 1,
    backgroundColor: "rgba(0,0,0,0.48)",
    justifyContent: "center",
    padding: SPACING.lg,
  },
  qsModalCard: {
    borderRadius: RADIUS.lg,
    borderWidth: 1,
    padding: SPACING.md,
    gap: 12,
    maxHeight: "80%",
  },
  qsOptionRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
    padding: 12,
    borderRadius: RADIUS.md,
    borderWidth: 1,
    marginBottom: 8,
  },
});
