import { apiRequest } from "./client";
import type {
  AuthConfigResponse,
  AuthResponse,
  ForgotPasswordResponse,
  ResetPasswordResponse,
  UserPreferences,
  UserProfile,
} from "./types";

export interface RegisterPayload {
  email: string;
  password: string;
  confirm_password: string;
  full_name: string;
  role: "student" | "teacher";
}

export type UpdateProfilePayload = Partial<
  Pick<
    UserProfile,
    | "full_name"
    | "role"
    | "school_name"
    | "department_name"
    | "academic_code"
    | "class_name"
    | "default_preset"
  >
>;

export interface UpdatePreferencesResponse {
  success: boolean;
  message: string;
  preferences: UserPreferences;
  user: UserProfile;
}

export interface ResetPasswordPayload {
  email: string;
  otp_code: string;
  new_password: string;
  confirm_password: string;
}

export async function fetchAuthConfigApi(): Promise<AuthConfigResponse> {
  return apiRequest<AuthConfigResponse>("/api/v1/auth/config", {
    method: "GET",
    skipAuth: true,
  });
}

export async function googleAuthApi(
  credential: string,
  role: "student" | "teacher" = "student"
): Promise<AuthResponse> {
  return apiRequest<AuthResponse>("/api/v1/auth/google", {
    method: "POST",
    skipAuth: true,
    body: { credential, role },
  });
}

export async function linkGoogleApi(credential: string): Promise<AuthResponse> {
  return apiRequest<AuthResponse>("/api/v1/auth/google/link", {
    method: "POST",
    requireAuth: true,
    body: { credential },
  });
}

export async function unlinkGoogleApi(): Promise<AuthResponse> {
  return apiRequest<AuthResponse>("/api/v1/auth/google/link", {
    method: "DELETE",
    requireAuth: true,
  });
}

export async function loginApi(
  email: string,
  password: string
): Promise<AuthResponse> {
  return apiRequest<AuthResponse>("/api/v1/auth/login", {
    method: "POST",
    skipAuth: true,
    body: {
      email: email.trim(),
      password,
    },
  });
}

export async function registerApi(
  payload: RegisterPayload
): Promise<AuthResponse> {
  return apiRequest<AuthResponse>("/api/v1/auth/register", {
    method: "POST",
    skipAuth: true,
    body: {
      email: payload.email.trim(),
      password: payload.password,
      confirm_password: payload.confirm_password,
      full_name: payload.full_name.trim(),
      role: payload.role,
    },
  });
}

export async function fetchMeApi(): Promise<{ user: UserProfile }> {
  return apiRequest<{ user: UserProfile }>("/api/v1/auth/me", {
    method: "GET",
    requireAuth: true,
  });
}

export async function updateProfileApi(
  payload: UpdateProfilePayload
): Promise<AuthResponse> {
  return apiRequest<AuthResponse>("/api/v1/auth/profile", {
    method: "PUT",
    requireAuth: true,
    body: payload,
  });
}

export async function updatePreferencesApi(
  patch: Partial<UserPreferences>
): Promise<UpdatePreferencesResponse> {
  return apiRequest<UpdatePreferencesResponse>("/api/v1/auth/preferences", {
    method: "PUT",
    requireAuth: true,
    body: patch,
  });
}

export async function changePasswordApi(
  old_password: string,
  new_password: string
): Promise<{ success: boolean; message: string }> {
  return apiRequest<{ success: boolean; message: string }>(
    "/api/v1/auth/change-password",
    {
      method: "POST",
      requireAuth: true,
      body: {
        old_password,
        new_password,
      },
    }
  );
}

export async function forgotPasswordApi(
  email: string
): Promise<ForgotPasswordResponse> {
  return apiRequest<ForgotPasswordResponse>("/api/v1/auth/forgot-password", {
    method: "POST",
    skipAuth: true,
    body: {
      email: email.trim(),
    },
  });
}

export async function resetPasswordApi(
  payload: ResetPasswordPayload
): Promise<ResetPasswordResponse> {
  return apiRequest<ResetPasswordResponse>("/api/v1/auth/reset-password", {
    method: "POST",
    skipAuth: true,
    body: {
      email: payload.email.trim(),
      otp_code: payload.otp_code.trim(),
      new_password: payload.new_password,
      confirm_password: payload.confirm_password,
    },
  });
}
