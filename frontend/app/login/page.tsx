"use client";

import { useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";

import { AuthDialog } from "@/components/auth-dialog";
import { Button } from "@/components/ui/button";
import { useAuth } from "@/hooks/use-auth";

export default function LoginPage() {
  const auth = useAuth();
  const router = useRouter();
  const searchParams = useSearchParams();
  const [open, setOpen] = useState(true);

  const next = searchParams.get("next") || "/";

  useEffect(() => {
    if (!auth.loading && auth.user) {
      router.replace(next);
    }
  }, [auth.loading, auth.user, next, router]);

  return (
    <main className="min-h-screen bg-background flex items-center justify-center p-6">
      <div className="w-full max-w-md">
        {!open && (
          <div className="rounded-2xl border bg-background p-6 shadow-sm">
            <div className="text-base font-semibold">需要登录</div>
            <div className="mt-2 text-sm text-muted-foreground">
              登录后才能聊天、上传文件与使用工作区功能。
            </div>
            <div className="mt-5 flex gap-2">
              <Button className="flex-1" onClick={() => setOpen(true)}>
                打开登录
              </Button>
              <Button
                className="flex-1"
                variant="outline"
                onClick={() => router.replace("/")}
              >
                返回主页
              </Button>
            </div>
          </div>
        )}
        <AuthDialog
          open={open}
          onOpenChange={setOpen}
          language="zh"
          onAuthenticated={(token, user) => {
            auth.login(token, user);
            router.replace(next);
          }}
        />
      </div>
    </main>
  );
}

