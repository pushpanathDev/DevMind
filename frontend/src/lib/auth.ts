export function getToken(): string | null {
  try {
    return localStorage.getItem("devmind_token");
  } catch {
    return null;
  }
}

export function setToken(token: string): void {
  try {
    localStorage.setItem("devmind_token", token);
  } catch {
    // Storage may be unavailable in restricted browser contexts.
  }
}

export function clearToken(): void {
  try {
    localStorage.removeItem("devmind_token");
  } catch {
    // Storage may be unavailable in restricted browser contexts.
  }
}

export function isAuthenticated(): boolean {
  return getToken() !== null;
}

export function getAuthHeader(): Record<string, string> {
  const token = getToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}
