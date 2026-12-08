import React from "react";
import { StyleSheet, Text, View } from "react-native";
import Svg, { Circle } from "react-native-svg";
import type { AuthorshipTier } from "../../api/types";
import { SPACING, useAppTheme } from "../../theme/theme";
import {
  getAuthorshipTierLabel,
  getLanguageLabel,
  stripLeadingSymbols,
  type SemanticTone,
} from "../../utils/formatters";
import { StatusBadge } from "../ui/Primitives";

interface VerdictRingProps {
  aiProbability: number;
  label: string;
  language: string;
  authorshipTier?: AuthorshipTier | string | null;
  detectedModel?: string | null;
  presetUsed?: string | null;
}

function resolveTierTone(code: string): SemanticTone {
  switch (code) {
    case "AI_PURE":
      return "danger";
    case "HYBRID_MIXED":
    case "AI_ASSISTED":
      return "warning";
    case "HUMAN_PURE":
      return "success";
    default:
      return "neutral";
  }
}

export function VerdictRing({
  aiProbability,
  label,
  language,
  authorshipTier,
  detectedModel,
  presetUsed,
}: VerdictRingProps) {
  const theme = useAppTheme();

  const safeProb = Number.isFinite(Number(aiProbability))
    ? Math.max(0, Math.min(1, Number(aiProbability)))
    : 0;
  const pct = safeProb * 100;

  const ringColor =
    pct >= 70
      ? theme.danger
      : pct >= 40
        ? theme.warning
        : theme.success;

  const isAi =
    label === "AI-generated" ||
    String(label || "").toLowerCase().includes("ai");
  const verdictTitle = isAi
    ? "Văn bản do AI sinh"
    : "Văn bản do Con người viết";

  const size = 98;
  const strokeWidth = 9;
  const center = size / 2;
  const radius = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;
  const strokeDashoffset = circumference * (1 - safeProb);

  const tierCode =
    typeof authorshipTier === "object" && authorshipTier !== null
      ? String(authorshipTier.code || "")
      : String(authorshipTier || "");
  const tierLabel = getAuthorshipTierLabel(
    tierCode ||
      (typeof authorshipTier === "object" && authorshipTier !== null
        ? authorshipTier.label_vi
        : "")
  );
  const tierReason =
    typeof authorshipTier === "object" && authorshipTier !== null
      ? stripLeadingSymbols(authorshipTier.reason)
      : "";
  const cleanModel = stripLeadingSymbols(detectedModel);
  const cleanPreset = stripLeadingSymbols(presetUsed);

  return (
    <View style={styles.container}>
      <View style={[styles.ringWrap, { width: size, height: size }]}>
        <Svg
          width={size}
          height={size}
          viewBox={`0 0 ${size} ${size}`}
          style={styles.svgRotated}
        >
          <Circle
            cx={center}
            cy={center}
            r={radius}
            stroke={theme.bgSubtle}
            strokeWidth={strokeWidth}
            fill="none"
          />
          <Circle
            cx={center}
            cy={center}
            r={radius}
            stroke={ringColor}
            strokeWidth={strokeWidth}
            strokeDasharray={circumference}
            strokeDashoffset={strokeDashoffset}
            strokeLinecap="round"
            fill="none"
          />
        </Svg>
        <View style={styles.ringCenter} pointerEvents="none">
          <Text style={[styles.pctValue, { color: ringColor }]}>
            {pct.toFixed(1)}%
          </Text>
          <Text style={[styles.pctCaption, { color: theme.textMuted }]}>
            Xác suất AI
          </Text>
        </View>
      </View>

      <View style={styles.metaCol}>
        <Text style={[styles.verdictTitle, { color: theme.text }]}>
          {verdictTitle}
        </Text>

        <View style={styles.badgeRow}>
          <StatusBadge label={tierLabel} tone={resolveTierTone(tierCode)} />
          <StatusBadge label={getLanguageLabel(language)} tone="info" />
        </View>

        {tierReason ? (
          <Text
            style={[styles.reasonText, { color: theme.textSub }]}
            numberOfLines={2}
          >
            {tierReason}
          </Text>
        ) : null}

        {cleanModel || cleanPreset ? (
          <Text
            style={[styles.modelText, { color: theme.textMuted }]}
            numberOfLines={1}
          >
            {[cleanModel, cleanPreset].filter(Boolean).join(" · ")}
          </Text>
        ) : null}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: {
    flexDirection: "row",
    alignItems: "center",
    gap: SPACING.lg,
  },
  ringWrap: {
    position: "relative",
    alignItems: "center",
    justifyContent: "center",
    flexShrink: 0,
  },
  svgRotated: {
    transform: [{ rotate: "-90deg" }],
  },
  ringCenter: {
    position: "absolute",
    top: 0,
    right: 0,
    bottom: 0,
    left: 0,
    alignItems: "center",
    justifyContent: "center",
  },
  pctValue: {
    fontSize: 18,
    fontWeight: "800",
    letterSpacing: -0.4,
  },
  pctCaption: {
    fontSize: 10.5,
    fontWeight: "600",
    marginTop: 1,
  },
  metaCol: {
    flex: 1,
    gap: 8,
  },
  verdictTitle: {
    fontSize: 17,
    fontWeight: "700",
    letterSpacing: -0.3,
    lineHeight: 22,
  },
  badgeRow: {
    flexDirection: "row",
    flexWrap: "wrap",
    gap: 6,
  },
  reasonText: {
    fontSize: 12.5,
    lineHeight: 18,
  },
  modelText: {
    fontSize: 11.5,
    fontWeight: "500",
  },
});
