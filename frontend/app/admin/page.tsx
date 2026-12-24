'use client';

import { useEffect, useState } from 'react';
import Sidebar from '../components/Sidebar';
import AdminPageGate from '../components/auth/AdminPageGate';
import { useAuth } from '../contexts/AuthContext';

interface PolicyEntry {
  key: string;
  access: 'guest' | 'admin';
  description: string;
}

interface AdminStatusResponse {
  user: {
    email: string;
    name: string;
    provider: string;
    role: string;
  };
  policies: PolicyEntry[];
  providers: { id: string; label: string }[];
}

function AdminConsoleContent() {
  const { logout } = useAuth();
  const [status, setStatus] = useState<AdminStatusResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function loadStatus() {
      try {
        const response = await fetch('/api/admin/status', {
          credentials: 'same-origin',
          cache: 'no-store',
        });
        if (!response.ok) {
          throw new Error(`Status check failed (${response.status})`);
        }
        const data = (await response.json()) as AdminStatusResponse;
        if (active) setStatus(data);
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : 'Failed to load admin status.');
        }
      }
    }
    void loadStatus();
    return () => {
      active = false;
    };
  }, []);

  return (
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

        {status && (
          <>
            <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
              <h2 className="text-lg font-semibold text-slate-800">Signed-in Admin</h2>
              <dl className="mt-3 grid grid-cols-1 gap-2 text-sm sm:grid-cols-3">
                <div>
                  <dt className="text-xs text-slate-500">Name</dt>
                  <dd className="font-medium text-slate-900">{status.user.name}</dd>
                </div>
                <div>
                  <dt className="text-xs text-slate-500">Email</dt>
                  <dd className="font-mono text-slate-900">{status.user.email}</dd>
                </div>
                <div>
                  <dt className="text-xs text-slate-500">Provider</dt>
                  <dd className="capitalize text-slate-900">{status.user.provider}</dd>
                </div>
              </dl>
            </section>

            <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
              <h2 className="text-lg font-semibold text-slate-800">Feature Access Policies</h2>
              <p className="mt-1 text-sm text-slate-600">
                Change any entry in <code className="font-mono">backend/auth/policy.py</code> or
                override keys with <code className="font-mono">OAUTH_ADMIN_ONLY_FEATURES</code>.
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
                              policy.access === 'admin'
                                ? 'bg-slate-900 text-white'
                                : 'bg-emerald-100 text-emerald-800'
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
          </>
        )}
      </div>
    </main>
  );
}

export default function AdminPage() {
  return (
    <div className="flex min-h-screen bg-slate-50">
      <Sidebar />
      <AdminPageGate feature="admin.page">
        <AdminConsoleContent />
      </AdminPageGate>
    </div>
  );
}
