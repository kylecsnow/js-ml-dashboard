"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { buildLoginHref } from "../../auth/policy";
import { useAuth } from "../../contexts/AuthContext";

export interface AdminOnlyProps {
  /** Optional named policy key from `backend/auth/policy.py`. Omit to require admin. */
  feature?: string;
  /**
   * How to render for guests:
   * - `hide` (default): render `fallback` or nothing.
   * - `disable`: render visibly disabled with a tooltip.
   * - `lock`: render a quiet link to `/admin?next=<currentPath>`.
   */
  mode?: "hide" | "disable" | "lock";
  lockedLabel?: string;
  fallback?: ReactNode;
  children: ReactNode;
}

/**
 * Wrap a control in `<AdminOnly>` to hide, disable, or lock it for guests.
 * This only changes what the UI shows. Pair with `Depends(require_admin)` or
 * `Depends(require_feature(...))` on its backend API routes.
 */
export default function AdminOnly({
  feature,
  mode = "hide",
  lockedLabel = "Admin sign-in required",
  fallback = null,
  children,
}: AdminOnlyProps) {
  const { can } = useAuth();
  const pathname = usePathname();

  if (can(feature)) {
    return <>{children}</>;
  }

  if (mode === "disable") {
    return (
      <span
        className="inline-flex cursor-not-allowed opacity-50"
        title={lockedLabel}
        aria-disabled="true"
      >
        <span className="pointer-events-none">{children}</span>
      </span>
    );
  }

  if (mode === "lock") {
    return (
      <Link
        href={buildLoginHref(pathname)}
        className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-slate-50 px-2.5 py-1 text-xs font-[family-name:var(--font-geist-mono)] text-slate-600 transition-colors hover:border-slate-400 hover:text-slate-900"
      >
        {lockedLabel}
      </Link>
    );
  }

  return <>{fallback}</>;
}
