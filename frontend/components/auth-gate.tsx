"use client";

import type React from "react";
import { useEffect } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";

import { useAuth } from "@/hooks/use-auth";

export function AuthGate({ children }: { children: React.ReactNode }) {
  const auth = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  useEffect(() => {
    if (auth.loading) return;
    if (auth.user) return;
    if (pathname === "/login") return;

    const nextPath = `${pathname}${searchParams?.toString() ? `?${searchParams.toString()}` : ""}`;
    router.replace(`/login?next=${encodeURIComponent(nextPath)}`);
  }, [auth.loading, auth.user, pathname, router, searchParams]);

  if (pathname === "/login") return <>{children}</>;

  if (auth.loading) {
    return (
      <main className="h-screen bg-background grid place-items-center">
        <div className="text-sm text-muted-foreground">Loading...</div>
      </main>
    );
  }

  if (!auth.user) {
    return (
      <main className="h-screen bg-background grid place-items-center">
        <div className="text-sm text-muted-foreground">Redirecting to sign in...</div>
      </main>
    );
  }

  return <>{children}</>;
}

