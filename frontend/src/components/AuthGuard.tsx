"use client";

import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { isAuthenticated } from "@/lib/auth";

export function AuthGuard({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [allowed, setAllowed] = useState(false);

  useEffect(() => {
    if (pathname === "/login" || pathname === "/auth/callback") {
      setAllowed(true);
      return;
    }

    if (isAuthenticated()) {
      setAllowed(true);
      return;
    }

    setAllowed(false);
    router.replace("/login");
  }, [pathname, router]);

  return allowed ? children : null;
}
