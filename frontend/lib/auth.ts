const AUTH_TOKEN_KEY = "deepanalyze.auth.token";

/** 登录/注册成功后置位，首页据此跳过「恢复上次会话」并进入欢迎页（刷新浏览器不会置位） */
const FRESH_LOGIN_CHAT_BOOTSTRAP_KEY = "deepanalyze.freshLoginChatBootstrap";

export const markFreshLoginChatBootstrap = (): void => {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.setItem(FRESH_LOGIN_CHAT_BOOTSTRAP_KEY, "1");
  } catch {
    /* ignore quota / private mode */
  }
};

/** 若存在标记则清除并返回 true（仅应调用一次） */
export const consumeFreshLoginChatBootstrap = (): boolean => {
  if (typeof window === "undefined") return false;
  try {
    if (window.sessionStorage.getItem(FRESH_LOGIN_CHAT_BOOTSTRAP_KEY) !== "1") {
      return false;
    }
    window.sessionStorage.removeItem(FRESH_LOGIN_CHAT_BOOTSTRAP_KEY);
    return true;
  } catch {
    return false;
  }
};

export const getAccessToken = (): string | null => {
  if (typeof window === "undefined") return null;
  return window.sessionStorage.getItem(AUTH_TOKEN_KEY);
};

export const setAccessToken = (token: string): void => {
  if (typeof window === "undefined") return;
  window.sessionStorage.setItem(AUTH_TOKEN_KEY, token);
};

export const clearAccessToken = (): void => {
  if (typeof window === "undefined") return;
  window.sessionStorage.removeItem(AUTH_TOKEN_KEY);
};
