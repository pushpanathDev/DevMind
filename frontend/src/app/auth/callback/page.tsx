import { Suspense } from "react";
import { CallbackHandler } from "./CallbackHandler";

export default function AuthCallbackPage() {
  return (
    <Suspense
      fallback={
        <main className="flex min-h-[calc(100vh-3rem)] items-center justify-center text-[13px] text-dm-text-3">
          Signing you in…
        </main>
      }
    >
      <CallbackHandler />
    </Suspense>
  );
}
