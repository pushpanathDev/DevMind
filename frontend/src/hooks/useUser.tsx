"use client";

import { createContext, useContext, useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { fetchCurrentUser } from "@/lib/api";
import { clearToken, isAuthenticated, setToken } from "@/lib/auth";
import { saveRepos } from "@/lib/savedRepos";
import type { User } from "@/lib/types";

interface UserState {
  user: User | null;
  loading: boolean;
  signIn: (token: string) => void;
  signOut: () => void;
}

const UserContext = createContext<UserState | null>(null);

/** Holds the signed-in user for the whole app. Mounted once in the root layout. */
export function UserProvider({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  // A reply that arrives after a newer sign-in or sign-out is ignored.
  const loadRef = useRef(0);

  const loadUser = async () => {
    const loadId = ++loadRef.current;
    setLoading(true);
    let current: User | null = null;
    try {
      current = (await fetchCurrentUser()) ?? null;
    } catch {
      // Not signed in, or the server is away.
    }
    if (loadId !== loadRef.current) return;
    setUser(current);
    setLoading(false);
  };

  useEffect(() => {
    if (isAuthenticated()) void loadUser();
    else setLoading(false);
  }, []);

  const signIn = (token: string) => {
    setToken(token);
    void loadUser();
  };

  const signOut = () => {
    ++loadRef.current;
    clearToken();
    saveRepos(null);
    setUser(null);
    setLoading(false);
    router.replace("/login");
  };

  return (
    <UserContext.Provider value={{ user, loading, signIn, signOut }}>
      {children}
    </UserContext.Provider>
  );
}

export function useUser(): UserState {
  const state = useContext(UserContext);
  if (!state) throw new Error("useUser needs UserProvider");
  return state;
}
