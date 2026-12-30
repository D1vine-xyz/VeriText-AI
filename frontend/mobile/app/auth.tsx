import { useState } from "react";
import {
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useRouter } from "expo-router";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Controller, useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import * as Haptics from "expo-haptics";
import {
  AlertCircle,
  ArrowLeft,
  BookOpen,
  CircleCheck,
  Eye,
  EyeOff,
  GraduationCap,
  KeyRound,
  LogIn,
  RefreshCw,
  Shield,
  UserRound,
} from "lucide-react-native";
import {
  fetchAuthConfigApi,
  forgotPasswordApi,
  loginApi,
  registerApi,
  resetPasswordApi,
} from "../src/api/auth";
import { ApiClientError } from "../src/api/client";
import type { ForgotPasswordResponse } from "../src/api/types";
import { useAuthStore } from "../src/stores/authStore";
import { useSettingsStore } from "../src/stores/settingsStore";
import { RADIUS, SPACING, useAppTheme } from "../src/theme/theme";
import {
  AppButton,
  Card,
  Divider,
  SegmentedControl,
  StatusBadge,
  TextField,
} from "../src/components/ui/Primitives";
import { stripLeadingSymbols } from "../src/utils/formatters";

type AuthMode = "login" | "register" | "forgot";

const loginSchema = z.object({
  email: z
    .string()
    .trim()
    .min(1, "Vui lòng nhập địa chỉ email.")
    .email("Địa chỉ email không đúng định dạng."),
  password: z
    .string()
    .min(1, "Vui lòng nhập mật khẩu.")
    .max(72, "Mật khẩu tối đa 72 ký tự."),
});

type LoginFormValues = z.infer<typeof loginSchema>;

const registerSchema = z
  .object({
    full_name: z
      .string()
      .trim()
      .min(2, "Họ và tên cần tối thiểu 2 ký tự.")
      .max(120, "Họ và tên tối đa 120 ký tự."),
    email: z
      .string()
      .trim()
      .min(1, "Vui lòng nhập địa chỉ email.")
      .email("Địa chỉ email không đúng định dạng."),
    password: z
      .string()
      .min(6, "Mật khẩu cần tối thiểu 6 ký tự.")
      .max(72, "Mật khẩu tối đa 72 ký tự."),
    confirm_password: z.string().min(1, "Vui lòng xác nhận lại mật khẩu."),
    role: z.enum(["student", "teacher"]),
  })
  .refine((data) => data.password === data.confirm_password, {
    message: "Mật khẩu xác nhận không khớp.",
    path: ["confirm_password"],
  });

type RegisterFormValues = z.infer<typeof registerSchema>;

const forgotEmailSchema = z.object({
  email: z
    .string()
    .trim()
    .min(1, "Vui lòng nhập email đã đăng ký.")
    .email("Địa chỉ email không đúng định dạng."),
});

type ForgotEmailFormValues = z.infer<typeof forgotEmailSchema>;

const resetPasswordSchema = z
  .object({
    otp_code: z
      .string()
      .trim()
      .regex(/^\d{6}$/, "Mã OTP phải gồm đúng 6 chữ số."),
    new_password: z
      .string()
      .min(6, "Mật khẩu mới cần tối thiểu 6 ký tự.")
      .max(72, "Mật khẩu tối đa 72 ký tự."),
    confirm_password: z.string().min(1, "Vui lòng xác nhận mật khẩu mới."),
  })
  .refine((data) => data.new_password === data.confirm_password, {
    message: "Mật khẩu xác nhận không khớp.",
    path: ["confirm_password"],
  });

type ResetPasswordFormValues = z.infer<typeof resetPasswordSchema>;

interface OtpStepMeta extends ForgotPasswordResponse {
  email: string;
}

function getErrorMessage(err: unknown): string {
  if (err instanceof ApiClientError) {
    return stripLeadingSymbols(err.detail) || err.detail;
  }
  if (err instanceof Error && err.message) {
    return stripLeadingSymbols(err.message) || err.message;
  }
  return "Đã xảy ra lỗi không xác định. Vui lòng thử lại.";
}

function triggerSuccessHaptic() {
  if (Platform.OS === "web") return;
  Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(
    () => undefined
  );
}

function PasswordInput({
  label,
  value,
  onChangeText,
  onBlur,
  placeholder,
  error,
  visible,
  onToggleVisible,
  returnKeyType = "done",
  onSubmitEditing,
}: {
  label: string;
  value: string;
  onChangeText: (next: string) => void;
  onBlur: () => void;
  placeholder: string;
  error?: string;
  visible: boolean;
  onToggleVisible: () => void;
  returnKeyType?: "next" | "done" | "go";
  onSubmitEditing?: () => void;
}) {
  const theme = useAppTheme();
  return (
    <View style={styles.fieldWrap}>
      <Text style={[styles.fieldLabel, { color: theme.textSub }]}>{label}</Text>
      <View
        style={[
          styles.passwordRow,
          {
            backgroundColor: theme.bgSubtle,
            borderColor: error ? theme.danger : theme.border,
          },
        ]}
      >
        <TextInput
          value={value}
          onChangeText={onChangeText}
          onBlur={onBlur}
          placeholder={placeholder}
          placeholderTextColor={theme.textMuted}
          secureTextEntry={!visible}
          autoCapitalize="none"
          autoCorrect={false}
          returnKeyType={returnKeyType}
          onSubmitEditing={onSubmitEditing}
          style={[styles.passwordInput, { color: theme.text }]}
        />
        <Pressable
          onPress={onToggleVisible}
          accessibilityRole="button"
          accessibilityLabel={visible ? "Ẩn mật khẩu" : "Hiện mật khẩu"}
          hitSlop={8}
          style={styles.eyeButton}
        >
          {visible ? (
            <EyeOff size={18} color={theme.textMuted} />
          ) : (
            <Eye size={18} color={theme.textMuted} />
          )}
        </Pressable>
      </View>
      {error ? (
        <Text style={[styles.fieldError, { color: theme.danger }]}>{error}</Text>
      ) : null}
    </View>
  );
}

export default function AuthScreen() {
  const theme = useAppTheme();
  const router = useRouter();
  const queryClient = useQueryClient();
  const setSession = useAuthStore((s) => s.setSession);
  const serverBaseUrl = useSettingsStore((s) => s.serverBaseUrl);

  const [mode, setMode] = useState<AuthMode>("login");
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [successBanner, setSuccessBanner] = useState<string | null>(null);

  const [showLoginPwd, setShowLoginPwd] = useState(false);
  const [showRegPwd, setShowRegPwd] = useState(false);
  const [showRegConfirmPwd, setShowRegConfirmPwd] = useState(false);
  const [showResetPwd, setShowResetPwd] = useState(false);
  const [showResetConfirmPwd, setShowResetConfirmPwd] = useState(false);

  const [demoLoadingRole, setDemoLoadingRole] = useState<
    "teacher" | "student" | null
  >(null);
  const [resendingOtp, setResendingOtp] = useState(false);
  const [otpMeta, setOtpMeta] = useState<OtpStepMeta | null>(null);

  const authConfigQuery = useQuery({
    queryKey: ["auth-config", serverBaseUrl],
    queryFn: fetchAuthConfigApi,
    staleTime: 60_000,
    retry: 0,
  });
  const googleOAuthReady = Boolean(authConfigQuery.data?.google_enabled);

  const loginForm = useForm<LoginFormValues>({
    resolver: zodResolver(loginSchema),
    defaultValues: { email: "", password: "" },
  });

  const registerForm = useForm<RegisterFormValues>({
    resolver: zodResolver(registerSchema),
    defaultValues: {
      full_name: "",
      email: "",
      password: "",
      confirm_password: "",
      role: "student",
    },
  });

  const forgotEmailForm = useForm<ForgotEmailFormValues>({
    resolver: zodResolver(forgotEmailSchema),
    defaultValues: { email: "" },
  });

  const resetForm = useForm<ResetPasswordFormValues>({
    resolver: zodResolver(resetPasswordSchema),
    defaultValues: {
      otp_code: "",
      new_password: "",
      confirm_password: "",
    },
  });

  const isBusy =
    loginForm.formState.isSubmitting ||
    registerForm.formState.isSubmitting ||
    forgotEmailForm.formState.isSubmitting ||
    resetForm.formState.isSubmitting ||
    demoLoadingRole !== null ||
    resendingOtp;

  const dismissAuth = () => {
    if (router.canGoBack()) {
      router.back();
    } else {
      router.replace("/(tabs)");
    }
  };

  const handleModeChange = (next: AuthMode) => {
    setMode(next);
    setErrorBanner(null);
    if (next !== "login") {
      setSuccessBanner(null);
    }
  };

  const completeAuthSession = async (
    accessToken: string,
    user: Parameters<typeof setSession>[1]
  ) => {
    await setSession(accessToken, user);
    await queryClient.invalidateQueries();
    triggerSuccessHaptic();
    dismissAuth();
  };

  const onSubmitLogin = loginForm.handleSubmit(async (values) => {
    setErrorBanner(null);
    setSuccessBanner(null);
    try {
      const res = await loginApi(values.email, values.password);
      await completeAuthSession(res.access_token, res.user);
    } catch (err) {
      setErrorBanner(getErrorMessage(err));
    }
  });

  const onSubmitRegister = registerForm.handleSubmit(async (values) => {
    setErrorBanner(null);
    setSuccessBanner(null);
    try {
      const res = await registerApi({
        full_name: values.full_name,
        email: values.email,
        password: values.password,
        confirm_password: values.confirm_password,
        role: values.role,
      });
      await completeAuthSession(res.access_token, res.user);
    } catch (err) {
      setErrorBanner(getErrorMessage(err));
    }
  });

  const onSubmitForgotEmail = forgotEmailForm.handleSubmit(async (values) => {
    setErrorBanner(null);
    setSuccessBanner(null);
    try {
      const res = await forgotPasswordApi(values.email);
      setOtpMeta({ ...res, email: values.email.trim() });
      resetForm.reset({
        otp_code: "",
        new_password: "",
        confirm_password: "",
      });
      triggerSuccessHaptic();
    } catch (err) {
      setErrorBanner(getErrorMessage(err));
    }
  });

  const handleResendOtp = async () => {
    if (!otpMeta || resendingOtp) return;
    setErrorBanner(null);
    setResendingOtp(true);
    try {
      const res = await forgotPasswordApi(otpMeta.email);
      setOtpMeta({ ...res, email: otpMeta.email });
      triggerSuccessHaptic();
    } catch (err) {
      setErrorBanner(getErrorMessage(err));
    } finally {
      setResendingOtp(false);
    }
  };

  const onSubmitResetPassword = resetForm.handleSubmit(async (values) => {
    if (!otpMeta) return;
    setErrorBanner(null);
    try {
      const res = await resetPasswordApi({
        email: otpMeta.email,
        otp_code: values.otp_code,
        new_password: values.new_password,
        confirm_password: values.confirm_password,
      });
      loginForm.setValue("email", res.email || otpMeta.email);
      loginForm.setValue("password", "");
      setOtpMeta(null);
      resetForm.reset();
      setMode("login");
      setSuccessBanner(
        stripLeadingSymbols(res.message) ||
          "Đặt lại mật khẩu thành công. Bạn có thể đăng nhập bằng mật khẩu mới."
      );
      triggerSuccessHaptic();
    } catch (err) {
      setErrorBanner(getErrorMessage(err));
    }
  });

  const handleDemoLogin = async (role: "teacher" | "student") => {
    if (isBusy) return;
    setErrorBanner(null);
    setSuccessBanner(null);
    setDemoLoadingRole(role);
    const email =
      role === "teacher" ? "giangvien@veritext.ai" : "sinhvien@veritext.ai";
    try {
      const res = await loginApi(email, "123456");
      await completeAuthSession(res.access_token, res.user);
    } catch (err) {
      setErrorBanner(getErrorMessage(err));
    } finally {
      setDemoLoadingRole(null);
    }
  };

  const openForgotFromLogin = () => {
    const typedEmail = loginForm.getValues("email").trim();
    if (typedEmail) {
      forgotEmailForm.setValue("email", typedEmail);
    }
    setOtpMeta(null);
    setErrorBanner(null);
    setSuccessBanner(null);
    setMode("forgot");
  };

  return (
    <SafeAreaView
      edges={["top", "left", "right", "bottom"]}
      style={[styles.safe, { backgroundColor: theme.bg }]}
    >
      <View
        style={[
          styles.topBar,
          { backgroundColor: theme.bg, borderBottomColor: theme.border },
        ]}
      >
        <Pressable
          onPress={dismissAuth}
          accessibilityRole="button"
          accessibilityLabel="Quay lại"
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
        <View style={styles.topBarCenter}>
          <Text style={[styles.topBarTitle, { color: theme.text }]}>
            Xác thực VeriText AI
          </Text>
          <Text
            numberOfLines={1}
            style={[styles.topBarSubtitle, { color: theme.textMuted }]}
          >
            {serverBaseUrl}
          </Text>
        </View>
        <View style={styles.topBarSpacer} />
      </View>

      <KeyboardAvoidingView
        style={styles.flex1}
        behavior={Platform.OS === "ios" ? "padding" : undefined}
      >
        <ScrollView
          style={styles.flex1}
          contentContainerStyle={styles.scrollContent}
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
        >
          <View style={styles.introBlock}>
            <View style={styles.introBadgeRow}>
              <StatusBadge label="SQL Server + JWT RBAC" tone="info" />
              <StatusBadge
                label={
                  googleOAuthReady
                    ? "Google OAuth 2.0: Đã bật"
                    : "Google OAuth 2.0: Sẵn sàng"
                }
                tone={googleOAuthReady ? "success" : "neutral"}
              />
            </View>
            <Text style={[styles.headline, { color: theme.text }]}>
              {mode === "login"
                ? "Đăng nhập tài khoản"
                : mode === "register"
                  ? "Tạo tài khoản mới"
                  : "Khôi phục mật khẩu qua OTP"}
            </Text>
            <Text style={[styles.leadText, { color: theme.textSub }]}>
              {mode === "login"
                ? "Đồng bộ lịch sử quét, lớp học phần và từ điển miễn trừ cá nhân với máy chủ VeriText AI."
                : mode === "register"
                  ? "Chọn đúng vai trò Sinh viên hoặc Giảng viên để kích hoạt phân quyền tương ứng."
                  : "Xác thực bằng mã OTP 6 chữ số có hiệu lực 10 phút được băm an toàn trong SQL Server."}
            </Text>
          </View>

          <SegmentedControl<AuthMode>
            value={mode}
            onChange={handleModeChange}
            options={[
              { value: "login", label: "Đăng nhập" },
              { value: "register", label: "Đăng ký" },
              { value: "forgot", label: "Quên mật khẩu" },
            ]}
          />

          {errorBanner ? (
            <View
              style={[
                styles.banner,
                {
                  backgroundColor: theme.dangerBg,
                  borderColor: theme.dangerBorder,
                },
              ]}
            >
              <AlertCircle
                size={18}
                color={theme.danger}
                style={styles.bannerIcon}
              />
              <Text style={[styles.bannerText, { color: theme.danger }]}>
                {errorBanner}
              </Text>
            </View>
          ) : null}

          {successBanner ? (
            <View
              style={[
                styles.banner,
                {
                  backgroundColor: theme.successBg,
                  borderColor: theme.successBorder,
                },
              ]}
            >
              <CircleCheck
                size={18}
                color={theme.success}
                style={styles.bannerIcon}
              />
              <Text style={[styles.bannerText, { color: theme.success }]}>
                {successBanner}
              </Text>
            </View>
          ) : null}

          {mode === "login" ? (
            <Card style={styles.formCard}>
              <Controller
                control={loginForm.control}
                name="email"
                render={({ field: { onChange, onBlur, value } }) => (
                  <TextField
                    label="Địa chỉ email"
                    placeholder="giangvien@veritext.ai"
                    value={value}
                    onChangeText={onChange}
                    onBlur={onBlur}
                    autoCapitalize="none"
                    autoCorrect={false}
                    keyboardType="email-address"
                    returnKeyType="next"
                    error={loginForm.formState.errors.email?.message}
                  />
                )}
              />

              <Controller
                control={loginForm.control}
                name="password"
                render={({ field: { onChange, onBlur, value } }) => (
                  <PasswordInput
                    label="Mật khẩu"
                    placeholder="Nhập mật khẩu"
                    value={value}
                    onChangeText={onChange}
                    onBlur={onBlur}
                    visible={showLoginPwd}
                    onToggleVisible={() => setShowLoginPwd((v) => !v)}
                    error={loginForm.formState.errors.password?.message}
                    onSubmitEditing={onSubmitLogin}
                  />
                )}
              />

              <View style={styles.inlineLinkRow}>
                <Pressable
                  onPress={openForgotFromLogin}
                  hitSlop={8}
                  disabled={isBusy}
                >
                  <Text style={[styles.inlineLink, { color: theme.info }]}>
                    Quên mật khẩu?
                  </Text>
                </Pressable>
              </View>

              <AppButton
                label="Đăng nhập"
                onPress={onSubmitLogin}
                loading={loginForm.formState.isSubmitting}
                disabled={isBusy}
                icon={<LogIn size={16} color={theme.primaryText} />}
              />
            </Card>
          ) : null}

          {mode === "register" ? (
            <Card style={styles.formCard}>
              <Controller
                control={registerForm.control}
                name="full_name"
                render={({ field: { onChange, onBlur, value } }) => (
                  <TextField
                    label="Họ và tên"
                    placeholder="Nguyễn Minh Khôi"
                    value={value}
                    onChangeText={onChange}
                    onBlur={onBlur}
                    autoCapitalize="words"
                    error={registerForm.formState.errors.full_name?.message}
                  />
                )}
              />

              <View style={styles.fieldWrap}>
                <Text style={[styles.fieldLabel, { color: theme.textSub }]}>
                  Vai trò tài khoản
                </Text>
                <Controller
                  control={registerForm.control}
                  name="role"
                  render={({ field: { value, onChange } }) => (
                    <View style={styles.roleRow}>
                      <Pressable
                        onPress={() => onChange("student")}
                        style={[
                          styles.roleCard,
                          {
                            backgroundColor:
                              value === "student"
                                ? theme.primaryBg
                                : theme.bgSubtle,
                            borderColor:
                              value === "student"
                                ? theme.primaryBg
                                : theme.border,
                          },
                        ]}
                      >
                        <GraduationCap
                          size={18}
                          color={
                            value === "student"
                              ? theme.primaryText
                              : theme.textSub
                          }
                        />
                        <View style={styles.flex1}>
                          <Text
                            style={[
                              styles.roleTitle,
                              {
                                color:
                                  value === "student"
                                    ? theme.primaryText
                                    : theme.text,
                              },
                            ]}
                          >
                            Sinh viên
                          </Text>
                          <Text
                            numberOfLines={1}
                            style={[
                              styles.roleDesc,
                              {
                                color:
                                  value === "student"
                                    ? theme.primaryText
                                    : theme.textMuted,
                                opacity: value === "student" ? 0.8 : 1,
                              },
                            ]}
                          >
                            Tự rà soát & lưu bài
                          </Text>
                        </View>
                      </Pressable>

                      <Pressable
                        onPress={() => onChange("teacher")}
                        style={[
                          styles.roleCard,
                          {
                            backgroundColor:
                              value === "teacher"
                                ? theme.primaryBg
                                : theme.bgSubtle,
                            borderColor:
                              value === "teacher"
                                ? theme.primaryBg
                                : theme.border,
                          },
                        ]}
                      >
                        <BookOpen
                          size={18}
                          color={
                            value === "teacher"
                              ? theme.primaryText
                              : theme.textSub
                          }
                        />
                        <View style={styles.flex1}>
                          <Text
                            style={[
                              styles.roleTitle,
                              {
                                color:
                                  value === "teacher"
                                    ? theme.primaryText
                                    : theme.text,
                              },
                            ]}
                          >
                            Giảng viên
                          </Text>
                          <Text
                            numberOfLines={1}
                            style={[
                              styles.roleDesc,
                              {
                                color:
                                  value === "teacher"
                                    ? theme.primaryText
                                    : theme.textMuted,
                                opacity: value === "teacher" ? 0.8 : 1,
                              },
                            ]}
                          >
                            Chấm lớp & phê duyệt
                          </Text>
                        </View>
                      </Pressable>
                    </View>
                  )}
                />
              </View>

              <Controller
                control={registerForm.control}
                name="email"
                render={({ field: { onChange, onBlur, value } }) => (
                  <TextField
                    label="Địa chỉ email"
                    placeholder="sv.khoi@university.edu.vn"
                    value={value}
                    onChangeText={onChange}
                    onBlur={onBlur}
                    autoCapitalize="none"
                    autoCorrect={false}
                    keyboardType="email-address"
                    error={registerForm.formState.errors.email?.message}
                  />
                )}
              />

              <Controller
                control={registerForm.control}
                name="password"
                render={({ field: { onChange, onBlur, value } }) => (
                  <PasswordInput
                    label="Mật khẩu (tối thiểu 6 ký tự)"
                    placeholder="Nhập mật khẩu"
                    value={value}
                    onChangeText={onChange}
                    onBlur={onBlur}
                    visible={showRegPwd}
                    onToggleVisible={() => setShowRegPwd((v) => !v)}
                    error={registerForm.formState.errors.password?.message}
                    returnKeyType="next"
                  />
                )}
              />

              <Controller
                control={registerForm.control}
                name="confirm_password"
                render={({ field: { onChange, onBlur, value } }) => (
                  <PasswordInput
                    label="Xác nhận mật khẩu"
                    placeholder="Nhập lại mật khẩu"
                    value={value}
                    onChangeText={onChange}
                    onBlur={onBlur}
                    visible={showRegConfirmPwd}
                    onToggleVisible={() => setShowRegConfirmPwd((v) => !v)}
                    error={
                      registerForm.formState.errors.confirm_password?.message
                    }
                    onSubmitEditing={onSubmitRegister}
                  />
                )}
              />

              <AppButton
                label="Tạo tài khoản"
                onPress={onSubmitRegister}
                loading={registerForm.formState.isSubmitting}
                disabled={isBusy}
                icon={<UserRound size={16} color={theme.primaryText} />}
              />
            </Card>
          ) : null}

          {mode === "forgot" ? (
            <Card style={styles.formCard}>
              <View style={styles.stepRow}>
                <StatusBadge
                  label={
                    otpMeta
                      ? "Bước 2/2: Xác thực OTP 6 số"
                      : "Bước 1/2: Gửi mã xác nhận"
                  }
                  tone={otpMeta ? "info" : "neutral"}
                />
                {otpMeta ? (
                  <Pressable
                    onPress={() => {
                      setOtpMeta(null);
                      setErrorBanner(null);
                    }}
                    hitSlop={8}
                    disabled={isBusy}
                  >
                    <Text style={[styles.inlineLink, { color: theme.textSub }]}>
                      Đổi email
                    </Text>
                  </Pressable>
                ) : null}
              </View>

              {!otpMeta ? (
                <>
                  <Controller
                    control={forgotEmailForm.control}
                    name="email"
                    render={({ field: { onChange, onBlur, value } }) => (
                      <TextField
                        label="Email tài khoản cần khôi phục"
                        placeholder="giangvien@veritext.ai"
                        value={value}
                        onChangeText={onChange}
                        onBlur={onBlur}
                        autoCapitalize="none"
                        autoCorrect={false}
                        keyboardType="email-address"
                        error={forgotEmailForm.formState.errors.email?.message}
                        onSubmitEditing={() => {
                          void onSubmitForgotEmail();
                        }}
                      />
                    )}
                  />

                  <AppButton
                    label="Gửi mã OTP 6 số"
                    onPress={onSubmitForgotEmail}
                    loading={forgotEmailForm.formState.isSubmitting}
                    disabled={isBusy}
                    icon={<KeyRound size={16} color={theme.primaryText} />}
                  />
                </>
              ) : (
                <>
                  <View
                    style={[
                      styles.infoBox,
                      {
                        backgroundColor: theme.bgSubtle,
                        borderColor: theme.border,
                      },
                    ]}
                  >
                    <Text style={[styles.infoBoxTitle, { color: theme.text }]}>
                      Tài khoản: {otpMeta.masked_email}
                    </Text>
                    <Text
                      style={[styles.infoBoxDesc, { color: theme.textSub }]}
                    >
                      {stripLeadingSymbols(otpMeta.message)} (hiệu lực{" "}
                      {otpMeta.expires_minutes} phút).
                    </Text>
                  </View>

                  {otpMeta.demo_otp ? (
                    <View
                      style={[
                        styles.demoOtpBox,
                        {
                          backgroundColor: theme.infoBg,
                          borderColor: theme.infoBorder,
                        },
                      ]}
                    >
                      <View style={styles.demoOtpHeader}>
                        <KeyRound size={16} color={theme.info} />
                        <Text
                          style={[styles.demoOtpLabel, { color: theme.info }]}
                        >
                          Mã OTP cục bộ (chưa bật SMTP)
                        </Text>
                      </View>
                      <View style={styles.demoOtpBody}>
                        <Text
                          selectable
                          style={[styles.demoOtpCode, { color: theme.text }]}
                        >
                          {otpMeta.demo_otp}
                        </Text>
                        <AppButton
                          label="Điền nhanh"
                          variant="outline"
                          compact
                          onPress={() => {
                            if (otpMeta.demo_otp) {
                              resetForm.setValue("otp_code", otpMeta.demo_otp, {
                                shouldValidate: true,
                              });
                            }
                          }}
                        />
                      </View>
                    </View>
                  ) : null}

                  <Controller
                    control={resetForm.control}
                    name="otp_code"
                    render={({ field: { onChange, onBlur, value } }) => (
                      <TextField
                        label="Mã OTP 6 chữ số"
                        placeholder="000000"
                        value={value}
                        onChangeText={(txt) =>
                          onChange(txt.replace(/[^\d]/g, "").slice(0, 6))
                        }
                        onBlur={onBlur}
                        keyboardType="number-pad"
                        maxLength={6}
                        style={styles.otpTextInput}
                        error={resetForm.formState.errors.otp_code?.message}
                      />
                    )}
                  />

                  <Controller
                    control={resetForm.control}
                    name="new_password"
                    render={({ field: { onChange, onBlur, value } }) => (
                      <PasswordInput
                        label="Mật khẩu mới (tối thiểu 6 ký tự)"
                        placeholder="Nhập mật khẩu mới"
                        value={value}
                        onChangeText={onChange}
                        onBlur={onBlur}
                        visible={showResetPwd}
                        onToggleVisible={() => setShowResetPwd((v) => !v)}
                        error={resetForm.formState.errors.new_password?.message}
                        returnKeyType="next"
                      />
                    )}
                  />

                  <Controller
                    control={resetForm.control}
                    name="confirm_password"
                    render={({ field: { onChange, onBlur, value } }) => (
                      <PasswordInput
                        label="Xác nhận mật khẩu mới"
                        placeholder="Nhập lại mật khẩu mới"
                        value={value}
                        onChangeText={onChange}
                        onBlur={onBlur}
                        visible={showResetConfirmPwd}
                        onToggleVisible={() =>
                          setShowResetConfirmPwd((v) => !v)
                        }
                        error={
                          resetForm.formState.errors.confirm_password?.message
                        }
                        onSubmitEditing={onSubmitResetPassword}
                      />
                    )}
                  />

                  <AppButton
                    label="Xác nhận đặt lại mật khẩu"
                    onPress={onSubmitResetPassword}
                    loading={resetForm.formState.isSubmitting}
                    disabled={isBusy}
                    icon={<CircleCheck size={16} color={theme.primaryText} />}
                  />

                  <AppButton
                    label="Gửi lại mã OTP"
                    variant="ghost"
                    compact
                    loading={resendingOtp}
                    disabled={isBusy}
                    icon={<RefreshCw size={14} color={theme.textSub} />}
                    onPress={handleResendOtp}
                  />
                </>
              )}
            </Card>
          ) : null}

          {mode === "login" || mode === "register" ? (
            <Card style={styles.demoCard}>
              <View style={styles.demoHeader}>
                <CircleCheck
                  size={16}
                  color={googleOAuthReady ? theme.success : theme.info}
                />
                <Text style={[styles.demoTitle, { color: theme.text }]}>
                  Đồng bộ tài khoản Google OAuth 2.0
                </Text>
                <StatusBadge
                  label={googleOAuthReady ? "Đã cấu hình" : "Chờ Client ID"}
                  tone={googleOAuthReady ? "success" : "neutral"}
                />
              </View>
              <Text style={[styles.demoDesc, { color: theme.textSub }]}>
                {googleOAuthReady
                  ? "Máy chủ đã kích hoạt GOOGLE_CLIENT_ID. Tài khoản đăng ký hoặc liên kết Google trên Web Workspace (/workspace) đồng bộ tức thì 100% lớp học và lịch sử trên Mobile."
                  : "Hệ thống hỗ trợ đăng nhập, đăng ký và liên kết tài khoản Google OAuth 2.0 (cấu hình GOOGLE_CLIENT_ID trong .env máy chủ) đồng bộ chung CSDL SQL Server với Mobile."}
              </Text>
            </Card>
          ) : null}

          <Card style={styles.demoCard}>
            <View style={styles.demoHeader}>
              <Shield size={16} color={theme.textSub} />
              <Text style={[styles.demoTitle, { color: theme.text }]}>
                Đăng nhập nhanh tài khoản mẫu
              </Text>
            </View>
            <Text style={[styles.demoDesc, { color: theme.textSub }]}>
              Phục vụ kiểm thử phân quyền RBAC trên máy chủ cục bộ (mật khẩu mặc
              định: 123456).
            </Text>
            <Divider />
            <View style={styles.demoButtons}>
              <AppButton
                label="Dùng thử Giảng viên"
                variant="secondary"
                compact
                loading={demoLoadingRole === "teacher"}
                disabled={isBusy}
                icon={<BookOpen size={15} color={theme.secondaryText} />}
                onPress={() => handleDemoLogin("teacher")}
              />
              <AppButton
                label="Dùng thử Sinh viên"
                variant="outline"
                compact
                loading={demoLoadingRole === "student"}
                disabled={isBusy}
                icon={<GraduationCap size={15} color={theme.text} />}
                onPress={() => handleDemoLogin("student")}
              />
            </View>
            <View style={styles.demoHintRow}>
              <Text style={[styles.demoHintMono, { color: theme.textMuted }]}>
                giangvien@veritext.ai · sinhvien@veritext.ai
              </Text>
            </View>
          </Card>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: {
    flex: 1,
  },
  flex1: {
    flex: 1,
  },
  topBar: {
    flexDirection: "row",
    alignItems: "center",
    paddingHorizontal: SPACING.lg,
    paddingVertical: SPACING.md,
    borderBottomWidth: 1,
    gap: SPACING.md,
  },
  backBtn: {
    width: 38,
    height: 38,
    borderRadius: RADIUS.md,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
  },
  topBarCenter: {
    flex: 1,
    alignItems: "center",
  },
  topBarTitle: {
    fontSize: 15,
    fontWeight: "700",
    letterSpacing: -0.2,
  },
  topBarSubtitle: {
    fontSize: 11.5,
    marginTop: 1,
    fontVariant: ["tabular-nums"],
  },
  topBarSpacer: {
    width: 38,
  },
  scrollContent: {
    padding: SPACING.lg,
    paddingBottom: 36,
    gap: SPACING.md,
  },
  introBlock: {
    gap: 6,
  },
  introBadgeRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
    marginBottom: 2,
  },
  headline: {
    fontSize: 22,
    fontWeight: "700",
    letterSpacing: -0.4,
  },
  leadText: {
    fontSize: 13.5,
    lineHeight: 20,
  },
  banner: {
    flexDirection: "row",
    alignItems: "flex-start",
    gap: 10,
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: SPACING.md,
  },
  bannerIcon: {
    marginTop: 1,
  },
  bannerText: {
    flex: 1,
    fontSize: 13,
    lineHeight: 19,
    fontWeight: "500",
  },
  formCard: {
    gap: SPACING.md,
  },
  fieldWrap: {
    gap: 6,
  },
  fieldLabel: {
    fontSize: 13,
    fontWeight: "600",
  },
  fieldError: {
    fontSize: 12,
    fontWeight: "500",
  },
  passwordRow: {
    minHeight: 46,
    borderWidth: 1,
    borderRadius: RADIUS.md,
    flexDirection: "row",
    alignItems: "center",
    paddingLeft: 14,
    paddingRight: 8,
  },
  passwordInput: {
    flex: 1,
    fontSize: 14,
    paddingVertical: 10,
  },
  eyeButton: {
    padding: 8,
    alignItems: "center",
    justifyContent: "center",
  },
  inlineLinkRow: {
    flexDirection: "row",
    justifyContent: "flex-end",
    marginTop: -4,
  },
  inlineLink: {
    fontSize: 13,
    fontWeight: "600",
  },
  roleRow: {
    flexDirection: "row",
    gap: SPACING.sm,
  },
  roleCard: {
    flex: 1,
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: SPACING.md,
    flexDirection: "row",
    alignItems: "center",
    gap: 10,
  },
  roleTitle: {
    fontSize: 13.5,
    fontWeight: "700",
  },
  roleDesc: {
    fontSize: 11.5,
    marginTop: 2,
  },
  stepRow: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: SPACING.sm,
  },
  infoBox: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: SPACING.md,
    gap: 4,
  },
  infoBoxTitle: {
    fontSize: 13.5,
    fontWeight: "700",
  },
  infoBoxDesc: {
    fontSize: 12.5,
    lineHeight: 18,
  },
  demoOtpBox: {
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: SPACING.md,
    gap: 10,
  },
  demoOtpHeader: {
    flexDirection: "row",
    alignItems: "center",
    gap: 6,
  },
  demoOtpLabel: {
    fontSize: 12.5,
    fontWeight: "700",
  },
  demoOtpBody: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: SPACING.md,
  },
  demoOtpCode: {
    fontSize: 24,
    fontWeight: "700",
    letterSpacing: 6,
    fontVariant: ["tabular-nums"],
  },
  otpTextInput: {
    fontSize: 18,
    fontWeight: "700",
    letterSpacing: 6,
    textAlign: "center",
    fontVariant: ["tabular-nums"],
  },
  demoCard: {
    gap: 8,
  },
  demoHeader: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
  },
  demoTitle: {
    fontSize: 14,
    fontWeight: "700",
  },
  demoDesc: {
    fontSize: 12.5,
    lineHeight: 18,
  },
  demoButtons: {
    gap: SPACING.sm,
  },
  demoHintRow: {
    alignItems: "center",
    marginTop: 2,
  },
  demoHintMono: {
    fontSize: 11.5,
    fontVariant: ["tabular-nums"],
  },
});
