"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { Loader2 } from "lucide-react";
import { useUser } from "@/hooks/useUser";

export function CallbackHandler() {
  const router = useRouter();
  const { signIn } = useUser();

  useEffect(() => {
    // The token travels in the URL fragment, which is never sent to a server.
    const token = new URLSearchParams(window.location.hash.slice(1)).get("token");
    if (token) {
      signIn(token);
      window.history.replaceState(null, "", window.location.pathname);
      router.replace("/");
    } else {
      router.replace("/login?error=auth_failed");
    }
    // Runs once: signIn changes on every render of the provider.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [router]);

  return (
    <main className="flex min-h-screen items-center justify-center px-5">
      <div className="flex items-center gap-3 text-base text-dm-text-2">
        <Loader2 className="h-4 w-4 animate-spin" />
        Signing you in…
      </div>
    </main>
  );
}
