"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import {
  DEFAULT_GUEST_FEATURES,
  GUEST_SESSION,
  type AuthSession,
  type AuthUser,
} from "../auth/policy";

export interface AuthContextValue {
  mode: "guest" | "authenticated";
  authenticated: boolean;
  isAdmin: boolean;
  isLoading: boolean;
  setupRequired: boolean;
  user: AuthUser | null;
  features: Record<string, boolean>;
  can: (feature?: string) => boolean;
  refresh: () => Promise<void>;
  login: (username: string, password: string) => Promise<string | null>;
  setup: (username: string, password: string) => Promise<string | null>;
  logout: () => Promise<void>;
}

function buildCan(
  isAdmin: boolean,
  features: Record<string, boolean>,
): (feature?: string) => boolean {
  return (feature?: string) => {
    if (!feature) return isAdmin;
    if (Object.prototype.hasOwnProperty.call(features, feature)) {
      return Boolean(features[feature]);
    }
    return isAdmin;
  };
}

function sessionFromPayload(data: Partial<AuthSession>): AuthSession {
  const authenticated = Boolean(data.authenticated);
  return {
    mode: authenticated ? "authenticated" : "guest",
    authenticated,
    is_admin: Boolean(data.is_admin),
    setup_required: Boolean(data.setup_required),
    user: data.user ?? null,
    features: {
      ...DEFAULT_GUEST_FEATURES,
      ...(data.features ?? {}),
    },
  };
}

function errorFromDetail(detail: unknown, fallback: string): string {
  if (typeof detail === "string" && detail) return detail;
  return fallback;
}

const DEFAULT_CONTEXT: AuthContextValue = {
  mode: "guest",
  authenticated: false,
  isAdmin: false,
  isLoading: false,
  setupRequired: true,
  user: null,
  features: { ...DEFAULT_GUEST_FEATURES },
  can: buildCan(false, { ...DEFAULT_GUEST_FEATURES }),
  refresh: async () => {},
  login: async () => null,
  setup: async () => null,
  logout: async () => {},
};

const AuthContext = createContext<AuthContextValue>(DEFAULT_CONTEXT);

interface AuthProviderProps {
  children: ReactNode;
  initialSession?: AuthSession;
  skipInitialFetch?: boolean;
}

export function AuthProvider({
  children,
  initialSession,
  skipInitialFetch = false,
}: AuthProviderProps) {
  const [session, setSession] = useState<AuthSession>(initialSession ?? GUEST_SESSION);
  const [isLoading, setIsLoading] = useState<boolean>(!initialSession && !skipInitialFetch);

  const refresh = useCallback(async () => {
    try {
      const response = await fetch("/api/auth/me", {
        credentials: "same-origin",
        cache: "no-store",
      });
      if (!response.ok) {
        setSession(GUEST_SESSION);
        return;
      }
      const data = (await response.json()) as Partial<AuthSession>;
      setSession(sessionFromPayload(data));
    } catch {
      setSession(GUEST_SESSION);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    if (skipInitialFetch) return;
    void refresh();
  }, [refresh, skipInitialFetch]);

  const postCredentials = useCallback(
    async (
      path: string,
      username: string,
      password: string,
      fallback: string,
    ): Promise<string | null> => {
      try {
        const response = await fetch(path, {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ username, password }),
        });
        const data = (await response.json()) as Partial<AuthSession> & { detail?: unknown };
        if (!response.ok) {
          return errorFromDetail(data.detail, fallback);
        }
        setSession(sessionFromPayload(data));
        return null;
      } catch {
        return fallback;
      }
    },
    [],
  );

  const login = useCallback(
    (username: string, password: string) =>
      postCredentials("/api/auth/login", username, password, "Sign-in failed."),
    [postCredentials],
  );

  const setup = useCallback(
    (username: string, password: string) =>
      postCredentials("/api/auth/setup", username, password, "Could not create the admin account."),
    [postCredentials],
  );

  const logout = useCallback(async () => {
    try {
      await fetch("/api/auth/logout", {
        method: "POST",
        credentials: "same-origin",
      });
    } finally {
      await refresh();
    }
  }, [refresh]);

  const value = useMemo<AuthContextValue>(
    () => ({
      mode: session.mode,
      authenticated: session.authenticated,
      isAdmin: session.is_admin,
      isLoading,
      setupRequired: session.setup_required,
      user: session.user,
      features: session.features,
      can: buildCan(session.is_admin, session.features),
      refresh,
      login,
      setup,
      logout,
    }),
    [session, isLoading, refresh, login, setup, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  return useContext(AuthContext);
}
