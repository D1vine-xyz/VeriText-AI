import { Platform } from "react-native";
import * as SecureStore from "expo-secure-store";
import AsyncStorage from "@react-native-async-storage/async-storage";

const WEB_FALLBACK_PREFIX = "veritext_secure_";

export async function getSecureItem(key: string): Promise<string | null> {
  if (Platform.OS === "web") {
    try {
      return await AsyncStorage.getItem(`${WEB_FALLBACK_PREFIX}${key}`);
    } catch {
      return null;
    }
  }
  try {
    return await SecureStore.getItemAsync(key);
  } catch {
    return null;
  }
}

export async function setSecureItem(key: string, value: string): Promise<void> {
  if (Platform.OS === "web") {
    try {
      await AsyncStorage.setItem(`${WEB_FALLBACK_PREFIX}${key}`, value);
    } catch {
      // Bỏ qua lỗi quota trên web fallback
    }
    return;
  }
  await SecureStore.setItemAsync(key, value);
}

export async function deleteSecureItem(key: string): Promise<void> {
  if (Platform.OS === "web") {
    try {
      await AsyncStorage.removeItem(`${WEB_FALLBACK_PREFIX}${key}`);
    } catch {
      // Bỏ qua
    }
    return;
  }
  try {
    await SecureStore.deleteItemAsync(key);
  } catch {
    // Bỏ qua
  }
}
