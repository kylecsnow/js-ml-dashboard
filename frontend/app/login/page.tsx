'use client';

import Link from 'next/link';
import { Suspense } from 'react';
import { useSearchParams } from 'next/navigation';
import AsciiFlowBackground from '../components/AsciiFlowBackground';
import { sanitizeNextPath } from '../auth/policy';
import { useAuth } from '../contexts/AuthContext';

const ERROR_MESSAGES: Record<string, string> = {
  access_denied: 'Sign-in was canceled at the identity provider.',
  invalid_state: 'Sign-in session expired or could not be verified. Please try again.',
  not_authorized: 'That account is not authorized to sign in to this application.',
  provider_not_configured: 'That sign-in provider is not configured on this server.',
  provider_error: 'Could not complete sign-in with the identity provider. Please try again.',
  unknown_provider: 'Unsupported sign-in provider.',
};

const CARD_CLASS =
  'relative z-10 flex w-full max-w-md flex-col gap-6 rounded-3xl border border-white/80 bg-white/75 px-8 py-8 shadow-[0_24px_80px_rgba(87,102,129,0.12)] backdrop-blur-[4px]';

function LoginCard() {
  const searchParams = useSearchParams();
  const { authenticated, isAdmin, isLoading, logout, providers, user } = useAuth();

  const nextPath = sanitizeNextPath(searchParams.get('next'));
  const errorCode = searchParams.get('error');
  const errorMessage = errorCode ? ERROR_MESSAGES[errorCode] ?? 'Sign-in failed.' : null;

  return (
    <main className={CARD_CLASS}>
      <div className="space-y-2">
        <p className="font-[family-name:var(--font-geist-mono)] text-xs uppercase tracking-[0.22em] text-slate-500">
          Account access
        </p>
        <h1 className="text-3xl font-semibold tracking-tight text-slate-800">Sign in</h1>
        <p className="text-sm text-slate-600">
          Visitors can browse the dashboard in guest mode without signing in. Authorized accounts
          unlock admin-only features.
        </p>
      </div>

      {errorMessage && (
        <div
          role="alert"
          className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
        >
          {errorMessage}
        </div>
      )}

      {isLoading ? (
        <p className="font-[family-name:var(--font-geist-mono)] text-xs text-slate-500">
          Checking session...
        </p>
      ) : authenticated && user ? (
        <div className="space-y-4">
          <div className="rounded-2xl border border-slate-200 bg-white/80 p-4 text-sm text-slate-700">
            <p className="font-semibold text-slate-900">{user.name}</p>
            <p className="font-[family-name:var(--font-geist-mono)] text-xs text-slate-500">
              {user.email} · {user.provider}
            </p>
            <p className="mt-2 inline-block rounded-full bg-slate-100 px-2.5 py-0.5 font-[family-name:var(--font-geist-mono)] text-[11px] uppercase tracking-wider text-slate-700">
              {isAdmin ? 'Admin' : 'Standard account'}
            </p>
          </div>

          <div className="flex flex-wrap gap-3">
            {isAdmin && (
              <Link
                href={nextPath !== '/' ? nextPath : '/admin'}
                className="inline-flex h-10 items-center justify-center rounded-full bg-foreground px-5 text-sm font-medium text-background transition-colors hover:bg-[#383838]"
              >
                Open Admin
              </Link>
            )}
            <Link
              href="/"
              className="inline-flex h-10 items-center justify-center rounded-full border border-slate-300 px-5 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-100"
            >
              Dashboard
            </Link>
            <button
              type="button"
              onClick={() => void logout()}
              className="inline-flex h-10 items-center justify-center rounded-full border border-slate-300 px-5 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-100"
            >
              Sign out
            </button>
          </div>
        </div>
      ) : providers.length > 0 ? (
        <div className="flex flex-col gap-3">
          {providers.map((provider) => {
            const href =
              nextPath !== '/'
                ? `/api/auth/login/${provider.id}?next=${encodeURIComponent(nextPath)}`
                : `/api/auth/login/${provider.id}`;
            return (
              <a
                key={provider.id}
                href={href}
                className="inline-flex h-11 w-full items-center justify-center rounded-full bg-foreground px-5 text-sm font-medium text-background transition-colors hover:bg-[#383838]"
              >
                Continue with {provider.label}
              </a>
            );
          })}
        </div>
      ) : (
        <div className="space-y-2 rounded-2xl border border-slate-200 bg-slate-50/90 p-4 text-xs text-slate-600">
          <p className="font-semibold text-slate-800">
            No sign-in provider is configured in this environment.
          </p>
          <p>
            Set <code className="font-mono">OAUTH_SESSION_SECRET</code>,{' '}
            <code className="font-mono">OAUTH_ADMIN_EMAILS</code>, and either{' '}
            <code className="font-mono">GOOGLE_OAUTH_CLIENT_ID</code> /{' '}
            <code className="font-mono">GOOGLE_OAUTH_CLIENT_SECRET</code> or{' '}
            <code className="font-mono">GITHUB_OAUTH_CLIENT_ID</code> /{' '}
            <code className="font-mono">GITHUB_OAUTH_CLIENT_SECRET</code>.
          </p>
        </div>
      )}

      <div className="border-t border-slate-200/80 pt-4">
        <Link
          href="/"
          className="font-[family-name:var(--font-geist-mono)] text-xs text-slate-500 transition-colors hover:text-slate-800"
        >
          &larr; Continue as guest
        </Link>
      </div>
    </main>
  );
}

export default function LoginPage() {
  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[radial-gradient(circle_at_20%_15%,#ffffff_0%,#f7f9fb_43%,#eff1f5_100%)] p-6 sm:p-10 font-[family-name:var(--font-geist-sans)]">
      <AsciiFlowBackground />
      <Suspense fallback={null}>
        <LoginCard />
      </Suspense>
    </div>
  );
}
