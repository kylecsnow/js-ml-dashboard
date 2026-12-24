"use client";

import Link from "next/link";
import { FormEvent, Suspense, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import AsciiFlowBackground from "../components/AsciiFlowBackground";
import { sanitizeNextPath } from "../auth/policy";
import { useAuth } from "../contexts/AuthContext";

const CARD_CLASS =
  "relative z-10 flex w-full max-w-md flex-col gap-6 rounded-3xl border border-white/80 bg-white/75 px-8 py-8 shadow-[0_24px_80px_rgba(87,102,129,0.12)] backdrop-blur-[4px]";

function LoginCard() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const { authenticated, isAdmin, isLoading, login, loginConfigured, logout, user } = useAuth();
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const nextPath = sanitizeNextPath(searchParams.get("next"));

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    const failure = await login(password);
    setSubmitting(false);
    if (failure) {
      setError(failure);
      return;
    }
    router.push(nextPath !== "/" ? nextPath : "/admin");
  }

  return (
    <main className={CARD_CLASS}>
      <div className="space-y-2">
        <p className="font-[family-name:var(--font-geist-mono)] text-xs uppercase tracking-[0.22em] text-slate-500">
          Account access
        </p>
        <h1 className="text-3xl font-semibold tracking-tight text-slate-800">Sign in</h1>
        <p className="text-sm text-slate-600">
          Visitors can browse the dashboard in guest mode without signing in. The admin passphrase
          unlocks extra pages and actions.
        </p>
      </div>

      {error && (
        <div
          role="alert"
          className="rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-800"
        >
          {error}
        </div>
      )}

      {isLoading ? (
        <p className="font-[family-name:var(--font-geist-mono)] text-xs text-slate-500">
          Checking session...
        </p>
      ) : authenticated && user ? (
        <div className="space-y-4">
          <p className="text-sm text-slate-700">
            Signed in as <span className="font-semibold">{user.name}</span>
            {isAdmin ? " (admin)" : ""}.
          </p>
          <div className="flex flex-wrap gap-3">
            <Link
              href={nextPath !== "/" ? nextPath : "/admin"}
              className="inline-flex h-10 items-center justify-center rounded-full bg-foreground px-5 text-sm font-medium text-background transition-colors hover:bg-[#383838]"
            >
              Open Admin
            </Link>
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
      ) : loginConfigured ? (
        <form onSubmit={onSubmit} className="flex flex-col gap-3">
          <label className="text-sm font-medium text-slate-700">
            Admin passphrase
            <input
              type="password"
              name="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className="mt-1 w-full rounded-lg border border-gray-300 px-4 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              required
            />
          </label>
          <button
            type="submit"
            disabled={submitting || !password}
            className="inline-flex h-11 w-full items-center justify-center rounded-full bg-foreground px-5 text-sm font-medium text-background transition-colors hover:bg-[#383838] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {submitting ? "Signing in..." : "Sign in"}
          </button>
        </form>
      ) : (
        <div className="space-y-2 rounded-2xl border border-slate-200 bg-slate-50/90 p-4 text-xs text-slate-600">
          <p className="font-semibold text-slate-800">Admin sign-in is not configured.</p>
          <p>
            Set <code className="font-mono">ADMIN_PASSWORD</code> and{" "}
            <code className="font-mono">AUTH_SESSION_SECRET</code> in the environment, then restart
            the backend.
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
