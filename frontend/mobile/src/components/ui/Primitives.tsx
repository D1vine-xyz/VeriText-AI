import React from "react";
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
  type StyleProp,
  type TextInputProps,
  type ViewStyle,
} from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { AlertCircle, Inbox, RefreshCw } from "lucide-react-native";
import { RADIUS, SPACING, useAppTheme } from "../../theme/theme";
import type { SemanticTone } from "../../utils/formatters";
import type { StrictnessPreset } from "../../api/types";
import { DETECTION_PRESETS, getPresetMeta } from "../../constants/presets";

export function ScreenContainer({
  children,
  scroll = true,
  refreshControl,
  contentStyle,
}: {
  children: React.ReactNode;
  scroll?: boolean;
  refreshControl?: React.ReactElement;
  contentStyle?: StyleProp<ViewStyle>;
}) {
  const theme = useAppTheme();
  if (!scroll) {
    return (
      <SafeAreaView
        edges={["top", "left", "right"]}
        style={[styles.safe, { backgroundColor: theme.bg }]}
      >
        <View style={[styles.flex1, contentStyle]}>{children}</View>
      </SafeAreaView>
    );
  }
  return (
    <SafeAreaView
      edges={["top", "left", "right"]}
      style={[styles.safe, { backgroundColor: theme.bg }]}
    >
      <ScrollView
        style={styles.flex1}
        contentContainerStyle={[styles.scrollContent, contentStyle]}
        keyboardShouldPersistTaps="handled"
        automaticallyAdjustKeyboardInsets
        showsVerticalScrollIndicator={false}
        refreshControl={refreshControl}
      >
        {children}
      </ScrollView>
    </SafeAreaView>
  );
}

export function Card({
  children,
  style,
}: {
  children: React.ReactNode;
  style?: StyleProp<ViewStyle>;
}) {
  const theme = useAppTheme();
  return (
    <View
      style={[
        styles.card,
        { backgroundColor: theme.card, borderColor: theme.border },
        style,
      ]}
    >
      {children}
    </View>
  );
}

export type ButtonVariant = "primary" | "secondary" | "outline" | "danger" | "ghost";

export function AppButton({
  label,
  onPress,
  variant = "primary",
  disabled = false,
  loading = false,
  icon,
  compact = false,
  style,
}: {
  label: string;
  onPress: () => void;
  variant?: ButtonVariant;
  disabled?: boolean;
  loading?: boolean;
  icon?: React.ReactNode;
  compact?: boolean;
  style?: StyleProp<ViewStyle>;
}) {
  const theme = useAppTheme();
  const isDisabled = disabled || loading;

  const bgMap: Record<ButtonVariant, string> = {
    primary: theme.primaryBg,
    secondary: theme.secondaryBg,
    outline: "transparent",
    danger: theme.dangerBg,
    ghost: "transparent",
  };
  const fgMap: Record<ButtonVariant, string> = {
    primary: theme.primaryText,
    secondary: theme.secondaryText,
    outline: theme.text,
    danger: theme.danger,
    ghost: theme.textSub,
  };
  const borderMap: Record<ButtonVariant, string> = {
    primary: theme.primaryBg,
    secondary: theme.border,
    outline: theme.borderStrong,
    danger: theme.dangerBorder,
    ghost: "transparent",
  };

  return (
    <Pressable
      onPress={onPress}
      disabled={isDisabled}
      accessibilityRole="button"
      style={({ pressed }) => [
        styles.button,
        compact && styles.buttonCompact,
        {
          backgroundColor: bgMap[variant],
          borderColor: borderMap[variant],
          opacity: isDisabled ? 0.55 : pressed ? 0.85 : 1,
        },
        style,
      ]}
    >
      {loading ? (
        <ActivityIndicator size="small" color={fgMap[variant]} />
      ) : (
        icon
      )}
      <Text
        numberOfLines={1}
        style={[
          styles.buttonLabel,
          compact && styles.buttonLabelCompact,
          { color: fgMap[variant] },
        ]}
      >
        {label}
      </Text>
    </Pressable>
  );
}

export function StatusBadge({
  label,
  tone = "neutral",
}: {
  label: string;
  tone?: SemanticTone;
}) {
  const theme = useAppTheme();
  const palette: Record<SemanticTone, { bg: string; fg: string; border: string }> = {
    danger: { bg: theme.dangerBg, fg: theme.danger, border: theme.dangerBorder },
    warning: { bg: theme.warningBg, fg: theme.warning, border: theme.warningBorder },
    success: { bg: theme.successBg, fg: theme.success, border: theme.successBorder },
    info: { bg: theme.infoBg, fg: theme.info, border: theme.infoBorder },
    neutral: { bg: theme.secondaryBg, fg: theme.textSub, border: theme.border },
  };
  const c = palette[tone];

  return (
    <View
      style={[
        styles.badge,
        { backgroundColor: c.bg, borderColor: c.border },
      ]}
    >
      <View style={[styles.badgeDot, { backgroundColor: c.fg }]} />
      <Text style={[styles.badgeText, { color: c.fg }]} numberOfLines={1}>
        {label}
      </Text>
    </View>
  );
}

export function SectionHeader({
  title,
  subtitle,
  right,
}: {
  title: string;
  subtitle?: string;
  right?: React.ReactNode;
}) {
  const theme = useAppTheme();
  return (
    <View style={styles.sectionHeader}>
      <View style={styles.flex1}>
        <Text style={[styles.sectionTitle, { color: theme.text }]}>{title}</Text>
        {subtitle ? (
          <Text style={[styles.sectionSubtitle, { color: theme.textSub }]}>
            {subtitle}
          </Text>
        ) : null}
      </View>
      {right}
    </View>
  );
}

export function TextField({
  label,
  error,
  containerStyle,
  ...rest
}: TextInputProps & {
  label?: string;
  error?: string;
  containerStyle?: StyleProp<ViewStyle>;
}) {
  const theme = useAppTheme();
  return (
    <View style={[styles.fieldWrap, containerStyle]}>
      {label ? (
        <Text style={[styles.fieldLabel, { color: theme.textSub }]}>{label}</Text>
      ) : null}
      <TextInput
        placeholderTextColor={theme.textMuted}
        {...rest}
        style={[
          styles.input,
          {
            backgroundColor: theme.bgSubtle,
            borderColor: error ? theme.danger : theme.border,
            color: theme.text,
          },
          rest.multiline && styles.inputMultiline,
          rest.style,
        ]}
      />
      {error ? (
        <Text style={[styles.fieldError, { color: theme.danger }]}>{error}</Text>
      ) : null}
    </View>
  );
}

export function SegmentedControl<T extends string>({
  options,
  value,
  onChange,
}: {
  options: { value: T; label: string }[];
  value: T;
  onChange: (next: T) => void;
}) {
  const theme = useAppTheme();
  return (
    <View
      style={[
        styles.segWrap,
        { backgroundColor: theme.bgSubtle, borderColor: theme.border },
      ]}
    >
      {options.map((opt) => {
        const active = opt.value === value;
        return (
          <Pressable
            key={opt.value}
            onPress={() => onChange(opt.value)}
            style={[
              styles.segBtn,
              active && {
                backgroundColor: theme.primaryBg,
              },
            ]}
          >
            <Text
              numberOfLines={1}
              style={[
                styles.segText,
                { color: active ? theme.primaryText : theme.textSub },
              ]}
            >
              {opt.label}
            </Text>
          </Pressable>
        );
      })}
    </View>
  );
}

export function PresetChipPicker({
  value,
  onChange,
  showDescription = true,
}: {
  value: StrictnessPreset;
  onChange: (next: StrictnessPreset) => void;
  showDescription?: boolean;
}) {
  const theme = useAppTheme();
  const activeMeta = getPresetMeta(value);
  return (
    <View style={styles.presetPickerWrap}>
      <View style={styles.presetChipGrid}>
        {DETECTION_PRESETS.map((item) => {
          const active = item.key === activeMeta.key;
          return (
            <Pressable
              key={item.key}
              onPress={() => onChange(item.key)}
              style={({ pressed }) => [
                styles.presetChipBtn,
                {
                  backgroundColor: active ? theme.primaryBg : theme.bgSubtle,
                  borderColor: active ? theme.primaryBg : theme.border,
                  opacity: pressed ? 0.82 : 1,
                },
              ]}
            >
              <Text
                numberOfLines={1}
                style={[
                  styles.presetChipLabel,
                  { color: active ? theme.primaryText : theme.text },
                ]}
              >
                {item.shortLabel}
              </Text>
              <Text
                style={[
                  styles.presetChipPct,
                  { color: active ? theme.primaryText : theme.textMuted },
                ]}
              >
                {Math.round(item.threshold * 100)}%
              </Text>
            </Pressable>
          );
        })}
      </View>
      {showDescription ? (
        <Text style={[styles.presetDesc, { color: theme.textMuted }]}>
          {activeMeta.label}: {activeMeta.description}
        </Text>
      ) : null}
    </View>
  );
}

export function EmptyState({
  title,
  description,
  actionLabel,
  onAction,
  icon,
}: {
  title: string;
  description: string;
  actionLabel?: string;
  onAction?: () => void;
  icon?: React.ReactNode;
}) {
  const theme = useAppTheme();
  return (
    <Card style={styles.stateCard}>
      <View
        style={[
          styles.stateIconBox,
          { backgroundColor: theme.secondaryBg, borderColor: theme.border },
        ]}
      >
        {icon || <Inbox size={22} color={theme.textSub} />}
      </View>
      <Text style={[styles.stateTitle, { color: theme.text }]}>{title}</Text>
      <Text style={[styles.stateDesc, { color: theme.textSub }]}>{description}</Text>
      {actionLabel && onAction ? (
        <AppButton
          label={actionLabel}
          onPress={onAction}
          compact
          style={styles.stateBtn}
        />
      ) : null}
    </Card>
  );
}

export function ErrorState({
  title = "Không thể tải dữ liệu",
  message,
  onRetry,
}: {
  title?: string;
  message: string;
  onRetry?: () => void;
}) {
  const theme = useAppTheme();
  return (
    <Card
      style={[
        styles.stateCard,
        { backgroundColor: theme.dangerBg, borderColor: theme.dangerBorder },
      ]}
    >
      <View
        style={[
          styles.stateIconBox,
          { backgroundColor: theme.card, borderColor: theme.dangerBorder },
        ]}
      >
        <AlertCircle size={22} color={theme.danger} />
      </View>
      <Text style={[styles.stateTitle, { color: theme.danger }]}>{title}</Text>
      <Text style={[styles.stateDesc, { color: theme.textSub }]}>{message}</Text>
      {onRetry ? (
        <AppButton
          label="Thử lại"
          variant="outline"
          compact
          icon={<RefreshCw size={15} color={theme.text} />}
          onPress={onRetry}
          style={styles.stateBtn}
        />
      ) : null}
    </Card>
  );
}

export function LoadingBlock({ message = "Đang tải dữ liệu..." }: { message?: string }) {
  const theme = useAppTheme();
  return (
    <Card style={styles.stateCard}>
      <ActivityIndicator size="small" color={theme.text} />
      <Text style={[styles.stateDesc, { color: theme.textSub, marginTop: 10 }]}>
        {message}
      </Text>
    </Card>
  );
}

export function Divider() {
  const theme = useAppTheme();
  return <View style={[styles.divider, { backgroundColor: theme.border }]} />;
}

const styles = StyleSheet.create({
  safe: { flex: 1 },
  flex1: { flex: 1 },
  scrollContent: {
    padding: SPACING.lg,
    paddingBottom: 40,
    gap: SPACING.md,
  },
  card: {
    borderWidth: 1,
    borderRadius: RADIUS.lg,
    padding: SPACING.lg,
  },
  button: {
    minHeight: 46,
    borderRadius: RADIUS.md,
    borderWidth: 1,
    paddingHorizontal: 16,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 8,
  },
  buttonCompact: {
    minHeight: 40,
    paddingHorizontal: 14,
  },
  buttonLabel: {
    fontSize: 14,
    fontWeight: "600",
  },
  buttonLabelCompact: {
    fontSize: 13,
  },
  badge: {
    flexDirection: "row",
    alignItems: "center",
    alignSelf: "flex-start",
    gap: 6,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: RADIUS.full,
    borderWidth: 1,
  },
  badgeDot: {
    width: 6,
    height: 6,
    borderRadius: 3,
  },
  badgeText: {
    fontSize: 12,
    fontWeight: "600",
  },
  sectionHeader: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "space-between",
    gap: 12,
    marginBottom: 4,
  },
  sectionTitle: {
    fontSize: 18,
    fontWeight: "700",
    letterSpacing: -0.2,
  },
  sectionSubtitle: {
    fontSize: 13,
    lineHeight: 19,
    marginTop: 2,
  },
  fieldWrap: {
    gap: 6,
  },
  fieldLabel: {
    fontSize: 13,
    fontWeight: "600",
  },
  input: {
    minHeight: 46,
    borderWidth: 1,
    borderRadius: RADIUS.md,
    paddingHorizontal: 14,
    paddingVertical: 10,
    fontSize: 14,
  },
  inputMultiline: {
    minHeight: 120,
    textAlignVertical: "top",
  },
  fieldError: {
    fontSize: 12,
    fontWeight: "500",
  },
  segWrap: {
    flexDirection: "row",
    borderWidth: 1,
    borderRadius: RADIUS.md,
    padding: 4,
    gap: 4,
  },
  segBtn: {
    flex: 1,
    minHeight: 38,
    borderRadius: RADIUS.sm,
    alignItems: "center",
    justifyContent: "center",
    paddingHorizontal: 8,
  },
  segText: {
    fontSize: 12.5,
    fontWeight: "600",
  },
  presetPickerWrap: {
    gap: 8,
  },
  presetChipGrid: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
  },
  presetChipBtn: {
    flexDirection: "row",
    alignItems: "center",
    gap: 5,
    paddingHorizontal: 10,
    paddingVertical: 7,
    borderRadius: RADIUS.sm,
    borderWidth: 1,
  },
  presetChipLabel: {
    fontSize: 12,
    fontWeight: "600",
  },
  presetChipPct: {
    fontSize: 11,
    fontWeight: "700",
    fontVariant: ["tabular-nums"],
  },
  presetDesc: {
    fontSize: 11.5,
    lineHeight: 16,
  },
  stateCard: {
    alignItems: "center",
    paddingVertical: 28,
    paddingHorizontal: 20,
  },
  stateIconBox: {
    width: 48,
    height: 48,
    borderRadius: 14,
    borderWidth: 1,
    alignItems: "center",
    justifyContent: "center",
    marginBottom: 12,
  },
  stateTitle: {
    fontSize: 15,
    fontWeight: "700",
    textAlign: "center",
  },
  stateDesc: {
    fontSize: 13,
    lineHeight: 19,
    textAlign: "center",
    marginTop: 6,
  },
  stateBtn: {
    marginTop: 14,
  },
  divider: {
    height: 1,
    width: "100%",
    marginVertical: 10,
  },
});
