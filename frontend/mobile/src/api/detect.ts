import { Platform } from "react-native";
import { apiRequest } from "./client";
import type { DetectFullResponse, StrictnessPreset } from "./types";

export interface DetectWebPayload {
  text: string;
  threshold: number;
  title?: string;
  language?: "vi" | "en" | null;
  strictness_preset?: StrictnessPreset | null;
  filter_quotes?: boolean;
  filter_references?: boolean;
  class_code?: string | null;
}

export interface DetectUploadPayload {
  uri: string;
  name: string;
  mimeType: string;
  webFile?: File;
  threshold: number;
  strictness_preset?: StrictnessPreset | null;
  filter_quotes?: boolean;
  filter_references?: boolean;
  language?: "vi" | "en" | null;
  class_code?: string | null;
}

export async function detectTextWebApi(
  payload: DetectWebPayload
): Promise<DetectFullResponse> {
  return apiRequest<DetectFullResponse>("/api/v1/detect/web", {
    method: "POST",
    timeoutMs: 90000,
    body: {
      text: payload.text,
      threshold: payload.threshold,
      title: payload.title,
      language: payload.language ?? null,
      strictness_preset: payload.strictness_preset ?? null,
      filter_quotes: Boolean(payload.filter_quotes),
      filter_references: Boolean(payload.filter_references),
      class_code: payload.class_code ?? null,
    },
  });
}

export async function detectUploadFileApi(
  payload: DetectUploadPayload
): Promise<DetectFullResponse> {
  const formData = new FormData();
  const safeName = payload.name || "document";
  const safeMime = payload.mimeType || "application/octet-stream";

  if (Platform.OS === "web") {
    if (payload.webFile) {
      formData.append("file", payload.webFile, safeName);
    } else {
      const response = await fetch(payload.uri);
      const blob = await response.blob();
      formData.append("file", blob, safeName);
    }
  } else {
    formData.append("file", {
      uri: payload.uri,
      name: safeName,
      type: safeMime,
    } as unknown as Blob);
  }

  formData.append("threshold", String(payload.threshold));
  if (payload.strictness_preset) {
    formData.append("strictness_preset", payload.strictness_preset);
  }
  formData.append("filter_quotes", payload.filter_quotes ? "true" : "false");
  formData.append(
    "filter_references",
    payload.filter_references ? "true" : "false"
  );
  if (payload.language) {
    formData.append("language", payload.language);
  }
  if (payload.class_code) {
    formData.append("class_code", payload.class_code);
  }

  return apiRequest<DetectFullResponse>("/api/v1/detect/upload", {
    method: "POST",
    formData,
    timeoutMs: 120000,
  });
}
