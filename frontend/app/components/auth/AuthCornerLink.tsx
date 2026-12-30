'use client';

import Link from 'next/link';
import { useAuth } from '../../contexts/AuthContext';

/**
 * Unobtrusive corner entry point on the homepage for signing into admin mode
 * without distracting visitors browsing in guest mode.
 */
export default function AuthCornerLink() {
  const { authenticated, isAdmin, isLoading, logout, user } = useAuth();

  if (isLoading) {
    return null;
  }

  if (authenticated && user) {
    return (
      <div className="fixed bottom-4 right-5 z-20 flex items-center gap-3 rounded-full border border-slate-200/80 bg-white/75 px-3.5 py-1.5 font-[family-name:var(--font-geist-mono)] text-[11px] text-slate-600 shadow-sm backdrop-blur-sm">
        {isAdmin ? (
          <Link
            href="/admin"
            className="font-medium text-slate-800 transition-colors hover:text-black"
          >
            Admin · {user.email}
          </Link>
        ) : (
          <span>{user.email}</span>
        )}
        <button
          type="button"
          onClick={() => void logout()}
          className="text-slate-400 transition-colors hover:text-slate-800"
        >
          Sign out
        </button>
      </div>
    );
  }

  return (
    <Link
      href="/login"
      className="fixed bottom-4 right-5 z-20 font-[family-name:var(--font-geist-mono)] text-[11px] tracking-wide text-slate-400/75 transition-colors hover:text-slate-700"
      aria-label="Admin sign in"
    >
      Sign in
    </Link>
  );
}
