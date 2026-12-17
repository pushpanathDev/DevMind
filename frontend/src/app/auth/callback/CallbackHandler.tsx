"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import { setToken } from "@/lib/auth";

export function CallbackHandler() {
  const router = useRouter();

  useEffect(() => {
    // The token travels in the URL fragment, which is never sent to a server.
    const token = new URLSearchParams(window.location.hash.slice(1)).get("token");
    if (token) {
      setToken(token);
      window.history.replaceState(null, "", window.location.pathname);
      router.replace("/");
    } else {
      router.replace("/login?error=auth_failed");
    }
  }, [router]);

  return (
    <main className="flex min-h-[calc(100vh-3rem)] items-center justify-center px-5">
      <div className="flex items-center gap-3 text-[13px] text-dm-text-3">
        <Loader2 className="h-4 w-4 animate-spin text-dm-accent" />
        Signing you in…
      </div>
    </main>
  );
}
