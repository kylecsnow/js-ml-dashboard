"use client";

import Link from "next/link";
import { FormEvent, Suspense, useEffect, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import AsciiFlowBackground from "../components/AsciiFlowBackground";
import Sidebar from "../components/Sidebar";
import { sanitizeNextPath } from "../auth/policy";
import { useAuth } from "../contexts/AuthContext";

const CARD_CLASS =
  "relative z-10 flex w-full max-w-md flex-col gap-6 rounded-3xl border border-white/80 bg-white/75 px-8 py-8 shadow-[0_24px_80px_rgba(87,102,129,0.12)] backdrop-blur-[4px]";

interface PolicyEntry {
  key: string;
  access: "guest" | "admin";
  description: string;
}

interface AdminStatusResponse {
  user: {
    name: string;
    role: string;
  };
  policies: PolicyEntry[];
}

function AdminAuthCard() {
  const searchParams = useSearchParams();
  const router = useRouter();
  const { login, setup, setupRequired } = useAuth();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const nextPath = sanitizeNextPath(searchParams.get("next"));
  const isSetup = setupRequired;

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    const failure = isSetup
      ? await setup(username, password)
      : await login(username, password);
    setSubmitting(false);
    if (failure) {
      setError(failure);
      return;
    }
    if (nextPath !== "/" && nextPath !== "/admin") {
      router.push(nextPath);
    }
  }

  return (
    <div className="relative flex min-h-screen items-center justify-center overflow-hidden bg-[radial-gradient(circle_at_20%_15%,#ffffff_0%,#f7f9fb_43%,#eff1f5_100%)] p-6 sm:p-10 font-[family-name:var(--font-geist-sans)]">
      <AsciiFlowBackground />
      <main className={CARD_CLASS}>
        <div className="space-y-2">
          <p className="font-[family-name:var(--font-geist-mono)] text-xs uppercase tracking-[0.22em] text-slate-500">
            Admin
          </p>
          <h1 className="text-3xl font-semibold tracking-tight text-slate-800">
            {isSetup ? "Create admin account" : "Sign in"}
          </h1>
          <p className="text-sm text-slate-600">
            {isSetup
              ? "Choose a username and password. This is the only admin account."
              : "Enter the admin username and password."}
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

        <form onSubmit={onSubmit} className="flex flex-col gap-3">
          <label className="text-sm font-medium text-slate-700">
            Username
            <input
              type="text"
              name="username"
              autoComplete="username"
              value={username}
              onChange={(event) => setUsername(event.target.value)}
              className="mt-1 w-full rounded-lg border border-gray-300 px-4 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              required
            />
          </label>
          <label className="text-sm font-medium text-slate-700">
            Password
            <input
              type="password"
              name="password"
              autoComplete={isSetup ? "new-password" : "current-password"}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              className="mt-1 w-full rounded-lg border border-gray-300 px-4 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
              required
              minLength={isSetup ? 8 : 1}
            />
          </label>
          <button
            type="submit"
            disabled={submitting || !username || !password}
            className="inline-flex h-11 w-full items-center justify-center rounded-full bg-foreground px-5 text-sm font-medium text-background transition-colors hover:bg-[#383838] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {submitting
              ? isSetup
                ? "Creating account..."
                : "Signing in..."
              : isSetup
                ? "Create account"
                : "Sign in"}
          </button>
        </form>

        <div className="border-t border-slate-200/80 pt-4">
          <Link
            href="/"
            className="font-[family-name:var(--font-geist-mono)] text-xs text-slate-500 transition-colors hover:text-slate-800"
          >
            &larr; Continue as guest
          </Link>
        </div>
      </main>
    </div>
  );
}

function AdminConsoleContent() {
  const { logout, user } = useAuth();
  const [status, setStatus] = useState<AdminStatusResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function loadStatus() {
      try {
        const response = await fetch("/api/admin/status", {
          credentials: "same-origin",
          cache: "no-store",
        });
        if (!response.ok) {
          throw new Error(`Status check failed (${response.status})`);
        }
        const data = (await response.json()) as AdminStatusResponse;
        if (active) setStatus(data);
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "Failed to load admin status.");
        }
      }
    }
    void loadStatus();
    return () => {
      active = false;
    };
  }, []);

  return (
    <div className="flex min-h-screen bg-slate-50">
      <Sidebar />
      <main className="flex-1 p-6 sm:p-10">
        <div className="mx-auto max-w-4xl space-y-6">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <p className="font-[family-name:var(--font-geist-mono)] text-xs uppercase tracking-[0.22em] text-slate-500">
                Admin only
              </p>
              <h1 className="text-3xl font-semibold tracking-tight text-slate-900">
                Access Control &amp; Session
              </h1>
            </div>
            <button
              type="button"
              onClick={() => void logout()}
              className="rounded-full border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 transition-colors hover:bg-slate-100"
            >
              Sign out
            </button>
          </div>

          {error && (
            <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800">
              {error}
            </div>
          )}

          {(status || user) && (
            <>
              <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
                <h2 className="text-lg font-semibold text-slate-800">Signed-in Admin</h2>
                <p className="mt-2 text-sm text-slate-700">
                  {(status?.user.name ?? user?.name) || "Admin"} ·{" "}
                  {status?.user.role ?? user?.role ?? "admin"}
                </p>
              </section>

              {status?.policies && (
                <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
                  <h2 className="text-lg font-semibold text-slate-800">Feature Access Policies</h2>
                  <p className="mt-1 text-sm text-slate-600">
                    Change any entry in <code className="font-mono">backend/auth/policy.py</code>{" "}
                    or override keys with <code className="font-mono">AUTH_ADMIN_ONLY_FEATURES</code>.
                  </p>
                  <div className="mt-4 overflow-x-auto">
                    <table className="w-full text-left text-sm">
                      <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                        <tr>
                          <th className="py-2 pr-4">Feature key</th>
                          <th className="py-2 pr-4">Access</th>
                          <th className="py-2">Description</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {status.policies.map((policy) => (
                          <tr key={policy.key}>
                            <td className="py-2.5 pr-4 font-mono text-xs text-slate-900">
                              {policy.key}
                            </td>
                            <td className="py-2.5 pr-4">
                              <span
                                className={`inline-block rounded-full px-2.5 py-0.5 font-mono text-xs ${
                                  policy.access === "admin"
                                    ? "bg-slate-900 text-white"
                                    : "bg-emerald-100 text-emerald-800"
                                }`}
                              >
                                {policy.access}
                              </span>
                            </td>
                            <td className="py-2.5 text-slate-600">{policy.description}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </section>
              )}
            </>
          )}
        </div>
      </main>
    </div>
  );
}

export default function AdminPage() {
  const { authenticated, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50">
        <p className="font-[family-name:var(--font-geist-mono)] text-sm text-slate-500">
          Checking session...
        </p>
      </div>
    );
  }

  if (authenticated) {
    return <AdminConsoleContent />;
  }

  return (
    <Suspense fallback={null}>
      <AdminAuthCard />
    </Suspense>
  );
}
