import { Suspense } from "react";
import { CallbackHandler } from "./CallbackHandler";

export default function AuthCallbackPage() {
  return (
    <Suspense
      fallback={
        <main className="flex min-h-screen items-center justify-center text-base text-dm-text-2">
          Signing you in…
        </main>
      }
    >
      <CallbackHandler />
    </Suspense>
  );
}
