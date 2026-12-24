export type AuthRole = 'admin' | 'user';

export interface AuthUser {
  sub: string;
  email: string;
  name: string;
  provider: string;
  role: AuthRole;
  avatar_url: string | null;
}

export interface OAuthProviderInfo {
  id: string;
  label: string;
}

export interface AuthSession {
  mode: 'guest' | 'authenticated';
  authenticated: boolean;
  is_admin: boolean;
  user: AuthUser | null;
  providers: OAuthProviderInfo[];
  features: Record<string, boolean>;
}

/**
 * Fallback feature flags used before `/api/auth/me` responds and in isolated
 * component tests rendered without `<AuthProvider>`. Matches the defaults in
 * `backend/auth/policy.py`; the backend response overrides this map once loaded.
 */
export const DEFAULT_GUEST_FEATURES: Readonly<Record<string, boolean>> = {
  'admin.page': false,
  'schemas.write': true,
  'chat.dataset_generator': true,
};

export const GUEST_SESSION: AuthSession = {
  mode: 'guest',
  authenticated: false,
  is_admin: false,
  user: null,
  providers: [],
  features: { ...DEFAULT_GUEST_FEATURES },
};

export function sanitizeNextPath(raw: string | null | undefined): string {
  if (!raw) return '/';
  const candidate = raw.trim();
  if (!candidate.startsWith('/') || candidate.startsWith('//')) return '/';
  if (candidate.includes('\\')) return '/';
  for (let i = 0; i < candidate.length; i += 1) {
    if (candidate.charCodeAt(i) < 32) return '/';
  }
  return candidate;
}

export function buildLoginHref(nextPath?: string | null): string {
  const safe = sanitizeNextPath(nextPath);
  if (safe === '/' || safe === '/login') {
    return '/login';
  }
  return `/login?next=${encodeURIComponent(safe)}`;
}
