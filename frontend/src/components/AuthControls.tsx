"use client";

import { useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { LogOut } from "lucide-react";
import { fetchCurrentUser } from "@/lib/api";
import { clearToken, isAuthenticated } from "@/lib/auth";
import type { User } from "@/lib/types";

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

export function UserProfile() {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);

  useEffect(() => {
    if (!isAuthenticated()) return;
    fetchCurrentUser()
      .then((currentUser) => {
        if (currentUser) setUser(currentUser);
      })
      .catch(() => setUser(null));
  }, []);

  const signOut = () => {
    clearToken();
    router.replace("/login");
  };

  if (!user) return null;

  const initials = user.name
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((part) => part[0]?.toUpperCase() ?? "")
    .join("");

  return (
    <div className="ml-2 flex items-center gap-2 border-l border-dm-border pl-3">
      {user.avatar_url ? (
        <img
          src={user.avatar_url}
          alt={`${user.name} avatar`}
          className="h-7 w-7 rounded-full border border-dm-border object-cover"
        />
      ) : (
        <span className="flex h-7 w-7 items-center justify-center rounded-full border border-dm-border bg-dm-elevated text-[10px] font-semibold text-dm-text-2">
          {initials || "?"}
        </span>
      )}
      <span className="hidden max-w-32 truncate text-[11px] font-medium text-dm-text-2 sm:inline">
        {user.name}
      </span>
      <button
        type="button"
        onClick={signOut}
        title="Sign out"
        aria-label="Sign out"
        className="rounded-md p-1.5 text-dm-text-3 transition-colors hover:bg-dm-elevated hover:text-dm-text-1"
      >
        <LogOut className="h-3.5 w-3.5" />
      </button>
    </div>
  );
}
