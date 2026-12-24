'use client';

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react';
import {
  DEFAULT_GUEST_FEATURES,
  GUEST_SESSION,
  type AuthSession,
  type AuthUser,
  type OAuthProviderInfo,
} from '../auth/policy';

export interface AuthContextValue {
  mode: 'guest' | 'authenticated';
  authenticated: boolean;
  isAdmin: boolean;
  isLoading: boolean;
  user: AuthUser | null;
  providers: OAuthProviderInfo[];
  features: Record<string, boolean>;
  can: (feature?: string) => boolean;
  refresh: () => Promise<void>;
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

const DEFAULT_CONTEXT: AuthContextValue = {
  mode: 'guest',
  authenticated: false,
  isAdmin: false,
  isLoading: false,
  user: null,
  providers: [],
  features: { ...DEFAULT_GUEST_FEATURES },
  can: buildCan(false, { ...DEFAULT_GUEST_FEATURES }),
  refresh: async () => {},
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
      const response = await fetch('/api/auth/me', {
        credentials: 'same-origin',
        cache: 'no-store',
      });
      if (!response.ok) {
        setSession(GUEST_SESSION);
        return;
      }
      const data = (await response.json()) as Partial<AuthSession>;
      const isAdmin = Boolean(data.is_admin);
      const authenticated = Boolean(data.authenticated);
      setSession({
        mode: authenticated ? 'authenticated' : 'guest',
        authenticated,
        is_admin: isAdmin,
        user: data.user ?? null,
        providers: Array.isArray(data.providers) ? data.providers : [],
        features: {
          ...DEFAULT_GUEST_FEATURES,
          ...(data.features ?? {}),
        },
      });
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

  const logout = useCallback(async () => {
    try {
      await fetch('/api/auth/logout', {
        method: 'POST',
        credentials: 'same-origin',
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
      user: session.user,
      providers: session.providers,
      features: session.features,
      can: buildCan(session.is_admin, session.features),
      refresh,
      logout,
    }),
    [session, isLoading, refresh, logout],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  return useContext(AuthContext);
}
