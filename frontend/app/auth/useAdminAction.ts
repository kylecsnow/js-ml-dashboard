"use client";

/**
 * UI-only permission wrapper for a handler. Stops a guest click from running
 * the action if they lack the required permission. This should not be treated 
 * as a standalone security boundary; be sure to gate the matching API route too.
 */

import { useCallback } from "react";
import { usePathname, useRouter } from "next/navigation";
import { buildLoginHref } from "./policy";
import { useAuth } from "../contexts/AuthContext";

export interface UseAdminActionOptions {
  /** Optional named policy key from `backend/auth/policy.py`. Omit to require admin. */
  feature?: string;
  /** What to do if a guest invokes `run()`: ignore, redirect to `/admin`, or run a callback. */
  onDenied?: "noop" | "redirect" | (() => void);
  deniedMessage?: string;
}

export interface AdminActionResult<TArgs extends unknown[]> {
  allowed: boolean;
  isLoading: boolean;
  run: (...args: TArgs) => void | Promise<void>;
  disabledReason: string | undefined;
}

/**
 * Guard any button click handler or action behind admin/feature access.
 */
export function useAdminAction<TArgs extends unknown[]>(
  action: (...args: TArgs) => void | Promise<void>,
  options: UseAdminActionOptions = {},
): AdminActionResult<TArgs> {
  const { feature, onDenied = "noop", deniedMessage = "Admin sign-in required." } = options;
  const { can, isLoading } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const allowed = can(feature);

  const run = useCallback(
    (...args: TArgs) => {
      if (allowed) {
        return action(...args);
      }
      if (onDenied === "redirect") {
        router.push(buildLoginHref(pathname));
      } else if (typeof onDenied === "function") {
        onDenied();
      }
      return undefined;
    },
    [allowed, action, onDenied, router, pathname],
  );

  return {
    allowed,
    isLoading,
    run,
    disabledReason: allowed ? undefined : deniedMessage,
  };
}
