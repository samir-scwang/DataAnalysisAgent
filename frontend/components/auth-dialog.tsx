"use client";

import type React from "react";
import { useMemo, useState } from "react";

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { API_URLS } from "@/lib/config";
import type { AuthUser } from "@/hooks/use-auth";

interface AuthDialogProps {
  open: boolean;
  language: "en" | "zh";
  onOpenChange: (open: boolean) => void;
  onAuthenticated: (token: string, user: AuthUser) => void;
}

type AuthMode = "login" | "register";

type AuthResponse = {
  user?: AuthUser;
  access_token?: string;
  token_type?: string;
  expires_in?: number;
  error?: {
    code?: string;
    message?: string;
  };
};

const zh = {
  title: "登录 DeepAnalyze",
  description: "注册或登录后，可同步你的账号信息与会话。",
  login: "登录",
  register: "注册",
  username: "用户名",
  email: "邮箱",
  loginField: "用户名或邮箱",
  password: "密码",
  usernamePlaceholder: "alice_01",
  emailPlaceholder: "alice@example.com",
  loginPlaceholder: "alice_01 或 alice@example.com",
  passwordPlaceholder: "至少 8 位",
  submitLogin: "登录",
  submitRegister: "创建账号",
  busy: "处理中...",
  genericError: "认证请求失败，请稍后再试",
};

const en = {
  title: "Sign in to DeepAnalyze",
  description: "Register or sign in to sync your account and sessions.",
  login: "Sign in",
  register: "Register",
  username: "Username",
  email: "Email",
  loginField: "Username or email",
  password: "Password",
  usernamePlaceholder: "alice_01",
  emailPlaceholder: "alice@example.com",
  loginPlaceholder: "alice_01 or alice@example.com",
  passwordPlaceholder: "At least 8 characters",
  submitLogin: "Sign in",
  submitRegister: "Create account",
  busy: "Working...",
  genericError: "Authentication request failed. Please try again.",
};

export function AuthDialog({
  open,
  language,
  onOpenChange,
  onAuthenticated,
}: AuthDialogProps) {
  const labels = language === "zh" ? zh : en;
  const [mode, setMode] = useState<AuthMode>("login");
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const submitLabel = useMemo(() => {
    if (submitting) return labels.busy;
    return mode === "login" ? labels.submitLogin : labels.submitRegister;
  }, [labels.busy, labels.submitLogin, labels.submitRegister, mode, submitting]);

  const submitAuth = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError("");
    setSubmitting(true);
    try {
      const endpoint = mode === "login" ? API_URLS.AUTH_LOGIN : API_URLS.AUTH_REGISTER;
      const body =
        mode === "login"
          ? { login: login.trim(), password }
          : { username: username.trim(), email: email.trim(), password };
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      const data = (await response.json().catch(() => ({}))) as AuthResponse;
      if (!response.ok || !data.access_token || !data.user) {
        setError(data.error?.message || labels.genericError);
        return;
      }
      onAuthenticated(data.access_token, data.user);
      setPassword("");
      onOpenChange(false);
    } catch (err) {
      console.warn("auth request failed", err);
      setError(labels.genericError);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{labels.title}</DialogTitle>
          <DialogDescription>{labels.description}</DialogDescription>
        </DialogHeader>

        <div className="grid grid-cols-2 gap-2 rounded-2xl bg-gray-100 p-1 dark:bg-gray-900">
          <Button
            type="button"
            variant={mode === "login" ? "default" : "ghost"}
            className="rounded-xl"
            onClick={() => {
              setMode("login");
              setError("");
            }}
          >
            {labels.login}
          </Button>
          <Button
            type="button"
            variant={mode === "register" ? "default" : "ghost"}
            className="rounded-xl"
            onClick={() => {
              setMode("register");
              setError("");
            }}
          >
            {labels.register}
          </Button>
        </div>

        <form className="space-y-4" onSubmit={submitAuth}>
          {mode === "register" ? (
            <>
              <div className="space-y-2">
                <Label htmlFor="auth-username">{labels.username}</Label>
                <Input
                  id="auth-username"
                  autoComplete="username"
                  value={username}
                  onChange={(event) => setUsername(event.target.value)}
                  placeholder={labels.usernamePlaceholder}
                  required
                  minLength={3}
                  maxLength={32}
                  pattern="[A-Za-z0-9_]+"
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="auth-email">{labels.email}</Label>
                <Input
                  id="auth-email"
                  type="email"
                  autoComplete="email"
                  value={email}
                  onChange={(event) => setEmail(event.target.value)}
                  placeholder={labels.emailPlaceholder}
                  required
                />
              </div>
            </>
          ) : (
            <div className="space-y-2">
              <Label htmlFor="auth-login">{labels.loginField}</Label>
              <Input
                id="auth-login"
                autoComplete="username"
                value={login}
                onChange={(event) => setLogin(event.target.value)}
                placeholder={labels.loginPlaceholder}
                required
              />
            </div>
          )}

          <div className="space-y-2">
            <Label htmlFor="auth-password">{labels.password}</Label>
            <Input
              id="auth-password"
              type="password"
              autoComplete={mode === "login" ? "current-password" : "new-password"}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder={labels.passwordPlaceholder}
              required
              minLength={8}
            />
          </div>

          {error && (
            <div className="rounded-xl border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700 dark:border-red-900/60 dark:bg-red-950/30 dark:text-red-200">
              {error}
            </div>
          )}

          <Button type="submit" className="w-full rounded-xl" disabled={submitting}>
            {submitLabel}
          </Button>
        </form>
      </DialogContent>
    </Dialog>
  );
}
