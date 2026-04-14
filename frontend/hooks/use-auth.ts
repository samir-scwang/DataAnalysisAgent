import { useCallback, useEffect, useState } from "react";

import {
  clearAccessToken,
  getAccessToken,
  markFreshLoginChatBootstrap,
  setAccessToken,
} from "@/lib/auth";
import { apiFetch } from "@/lib/api-client";
import { API_URLS } from "@/lib/config";

export interface AuthUser {
  user_id: string;
  username: string;
  email: string;
  status: string;
  created_at: string;
}

export function useAuth() {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [loading, setLoading] = useState(Boolean(getAccessToken()));

  const refreshMe = useCallback(async () => {
    const token = getAccessToken();
    if (!token) {
      setUser(null);
      setLoading(false);
      return null;
    }
    setLoading(true);
    try {
      const response = await apiFetch(API_URLS.AUTH_ME, { cache: "no-store" });
      if (!response.ok) {
        clearAccessToken();
        setUser(null);
        return null;
      }
      const data = await response.json();
      setUser(data?.user ?? null);
      return data?.user ?? null;
    } finally {
      setLoading(false);
    }
  }, []);

  const login = useCallback((token: string, nextUser?: AuthUser | null) => {
    markFreshLoginChatBootstrap();
    setAccessToken(token);
    setUser(nextUser ?? null);
  }, []);

  const logout = useCallback(() => {
    clearAccessToken();
    setUser(null);
  }, []);

  useEffect(() => {
    void refreshMe();
  }, [refreshMe]);

  return { user, loading, login, logout, refreshMe };
}
