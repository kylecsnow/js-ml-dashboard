'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useAuth } from '../../contexts/AuthContext';

/**
 * Floating top-right session pill shown only while signed in as admin.
 * Hidden in guest mode (never advertises /admin) and hidden on /admin itself,
 * where the console header already shows the session and Sign out control.
 */
export default function AdminSessionBadge() {
  const pathname = usePathname();
  const { authenticated, logout, user } = useAuth();

  if (!authenticated || !user || pathname === '/admin') {
    return null;
  }

  return (
    <div
      role="region"
      aria-label="Admin session"
      className="fixed right-4 top-[max(1rem,env(safe-area-inset-top))] z-30 flex items-center gap-1 rounded-full border border-slate-200/90 bg-white/85 py-1 pl-3 pr-1.5 font-[family-name:var(--font-geist-sans)] text-xs text-slate-700 shadow-[0_4px_20px_rgba(15,23,42,0.08)] backdrop-blur-md"
    >
      <Link
        href="/admin"
        title="Open admin console"
        className="flex items-center gap-2 rounded-full py-1 pr-2 text-slate-700 transition-colors hover:text-slate-950"
      >
        <span
          className="h-2 w-2 rounded-full bg-emerald-500 ring-2 ring-emerald-500/20"
          aria-hidden="true"
        />
        <span className="max-w-[140px] truncate font-medium text-slate-900">{user.name}</span>
      </Link>
      <span className="h-3.5 w-px bg-slate-200" aria-hidden="true" />
      <button
        type="button"
        onClick={() => void logout()}
        className="inline-flex items-center rounded-full bg-transparent px-2.5 py-1 text-xs font-medium text-slate-600 transition-colors hover:bg-slate-100 hover:text-slate-950"
      >
        Sign out
      </button>
    </div>
  );
}
