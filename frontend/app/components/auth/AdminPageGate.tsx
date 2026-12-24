'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import type { ReactNode } from 'react';
import { buildLoginHref } from '../../auth/policy';
import { useAuth } from '../../contexts/AuthContext';

export interface AdminPageGateProps {
  /** Optional named policy key from `backend/auth/policy.py`. Omit to require admin. */
  feature?: string;
  title?: string;
  description?: string;
  children: ReactNode;
}

/**
 * Wrap any page's main body in `<AdminPageGate>` to block guest access cleanly
 * before child effects fire. Pair with `Depends(require_admin)` or
 * `Depends(require_feature(...))` on its backend API routes.
 */
export default function AdminPageGate({
  feature,
  title = 'Admin access required',
  description = 'This page is not available in guest mode. Sign in with an authorized account to continue.',
  children,
}: AdminPageGateProps) {
  const { authenticated, can, isLoading, logout, user } = useAuth();
  const pathname = usePathname();

  if (isLoading) {
    return (
      <div className="flex flex-1 items-center justify-center p-10">
        <p className="font-[family-name:var(--font-geist-mono)] text-sm text-slate-500">
          Checking access...
        </p>
      </div>
    );
  }

  if (can(feature)) {
    return <>{children}</>;
  }

  return (
    <div className="flex flex-1 items-center justify-center p-6 sm:p-10">
      <div className="w-full max-w-md space-y-5 rounded-3xl border border-slate-200 bg-white p-8 shadow-[0_24px_80px_rgba(87,102,129,0.12)]">
        <div className="space-y-2">
          <p className="font-[family-name:var(--font-geist-mono)] text-xs uppercase tracking-[0.22em] text-slate-500">
            Restricted area
          </p>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-800">{title}</h1>
          <p className="text-sm text-slate-600">{description}</p>
        </div>

        {authenticated && user ? (
          <div className="space-y-3 rounded-xl border border-amber-200 bg-amber-50 p-3 text-xs text-amber-900">
            <p>
              Signed in as <span className="font-semibold">{user.email}</span>, which does not have
              admin access.
            </p>
            <div className="flex flex-wrap gap-3">
              <button
                type="button"
                onClick={() => void logout()}
                className="rounded-full bg-slate-900 px-4 py-2 text-xs font-medium text-white transition-colors hover:bg-slate-700"
              >
                Sign out
              </button>
              <Link
                href="/"
                className="rounded-full border border-slate-300 px-4 py-2 text-xs font-medium text-slate-700 transition-colors hover:bg-slate-100"
              >
                Return home
              </Link>
            </div>
          </div>
        ) : (
          <div className="flex flex-wrap items-center gap-3">
            <Link
              href={buildLoginHref(pathname)}
              className="inline-flex h-10 items-center justify-center rounded-full bg-foreground px-5 text-sm font-medium text-background transition-colors hover:bg-[#383838]"
            >
              Sign in
            </Link>
            <Link
              href="/"
              className="inline-flex h-10 items-center justify-center rounded-full border border-slate-300 px-5 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-100"
            >
              Continue as guest
            </Link>
          </div>
        )}
      </div>
    </div>
  );
}
