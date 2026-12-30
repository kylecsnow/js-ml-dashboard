import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { ReactNode } from 'react';
import { AuthProvider } from '../../app/contexts/AuthContext';
import {
  buildLoginHref,
  GUEST_SESSION,
  sanitizeNextPath,
  type AuthSession,
} from '../../app/auth/policy';
import { useAdminAction } from '../../app/auth/useAdminAction';
import AdminOnly from '../../app/components/auth/AdminOnly';
import AdminPageGate from '../../app/components/auth/AdminPageGate';
import AdminSessionBadge from '../../app/components/auth/AdminSessionBadge';
import Sidebar from '../../app/components/Sidebar';
import AdminPage from '../../app/admin/page';

const navMock = vi.hoisted(() => ({
  pathname: '/overview',
  searchParams: new URLSearchParams(),
  push: vi.fn(),
}));

vi.mock('next/navigation', () => ({
  usePathname: () => navMock.pathname,
  useSearchParams: () => navMock.searchParams,
  useRouter: () => ({ push: navMock.push }),
}));

vi.mock('next/link', () => ({
  default: ({
    children,
    href,
    className,
    'aria-label': ariaLabel,
  }: {
    children: ReactNode;
    href: string;
    className?: string;
    'aria-label'?: string;
  }) => (
    <a href={href} className={className} aria-label={ariaLabel}>
      {children}
    </a>
  ),
}));

vi.mock('../../app/components/AsciiFlowBackground', () => ({
  default: () => null,
}));

const ADMIN_SESSION: AuthSession = {
  mode: 'authenticated',
  authenticated: true,
  is_admin: true,
  user: { role: 'admin', name: 'kyle' },
  features: {
    'admin.page': true,
    'schemas.write': true,
    'chat.dataset_generator': true,
  },
};

const CONFIGURED_GUEST: AuthSession = {
  ...GUEST_SESSION,
};

function renderWithAuth(ui: ReactNode, session: AuthSession = GUEST_SESSION) {
  return render(
    <AuthProvider initialSession={session} skipInitialFetch>
      {ui}
    </AuthProvider>,
  );
}

describe('auth policy helpers', () => {
  it('sanitizes internal next paths and rejects external URLs', () => {
    expect(sanitizeNextPath('/admin')).toBe('/admin');
    expect(sanitizeNextPath('/overview?tab=1')).toBe('/overview?tab=1');
    expect(sanitizeNextPath('//evil.example')).toBe('/');
    expect(sanitizeNextPath('https://evil.example')).toBe('/');
    expect(sanitizeNextPath('/\\evil.example')).toBe('/');
    expect(buildLoginHref('/admin')).toBe('/admin');
    expect(buildLoginHref('/')).toBe('/admin');
    expect(buildLoginHref('/overview')).toBe('/admin?next=%2Foverview');
  });
});

describe('AdminOnly and useAdminAction', () => {
  beforeEach(() => {
    navMock.pathname = '/dataset-generator';
    navMock.push.mockReset();
  });

  it('hides, disables, or locks controls for guests and reveals them for admins', () => {
    const { unmount } = renderWithAuth(
      <div>
        <AdminOnly>
          <button type="button">Secret Action</button>
        </AdminOnly>
        <AdminOnly mode="disable">
          <button type="button">Disabled Action</button>
        </AdminOnly>
        <AdminOnly mode="lock" lockedLabel="Sign in to edit">
          <button type="button">Locked Action</button>
        </AdminOnly>
      </div>,
      GUEST_SESSION,
    );

    expect(screen.queryByRole('button', { name: 'Secret Action' })).not.toBeInTheDocument();
    expect(screen.getByTitle('Admin sign-in required')).toHaveAttribute('aria-disabled', 'true');
    expect(screen.getByRole('link', { name: 'Sign in to edit' })).toHaveAttribute(
      'href',
      '/admin?next=%2Fdataset-generator',
    );
    unmount();

    renderWithAuth(
      <div>
        <AdminOnly>
          <button type="button">Secret Action</button>
        </AdminOnly>
        <AdminOnly mode="lock" lockedLabel="Sign in to edit">
          <button type="button">Locked Action</button>
        </AdminOnly>
      </div>,
      ADMIN_SESSION,
    );

    expect(screen.getByRole('button', { name: 'Secret Action' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Locked Action' })).toBeInTheDocument();
  });

  it('blocks imperative actions in guest mode and runs them for admins', async () => {
    const user = userEvent.setup();
    const spy = vi.fn();

    function ActionProbe() {
      const guarded = useAdminAction(spy, { feature: 'schemas.write', onDenied: 'redirect' });
      return (
        <button type="button" onClick={() => guarded.run('id-1')}>
          Delete
        </button>
      );
    }

    const { unmount } = renderWithAuth(<ActionProbe />, {
      ...GUEST_SESSION,
      features: { ...GUEST_SESSION.features, 'schemas.write': false },
    });
    await user.click(screen.getByRole('button', { name: 'Delete' }));
    expect(spy).not.toHaveBeenCalled();
    expect(navMock.push).toHaveBeenCalledWith('/admin?next=%2Fdataset-generator');
    unmount();

    renderWithAuth(<ActionProbe />, ADMIN_SESSION);
    await user.click(screen.getByRole('button', { name: 'Delete' }));
    expect(spy).toHaveBeenCalledWith('id-1');
  });
});

describe('AdminPageGate', () => {
  beforeEach(() => {
    navMock.pathname = '/admin';
  });

  it('blocks guests without mounting restricted children', () => {
    const mountSpy = vi.fn();
    function Protected() {
      mountSpy();
      return <div>Admin Dashboard Body</div>;
    }

    renderWithAuth(
      <AdminPageGate feature="admin.page">
        <Protected />
      </AdminPageGate>,
      GUEST_SESSION,
    );

    expect(mountSpy).not.toHaveBeenCalled();
    expect(screen.getByText('Admin access required')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Sign in' })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Continue as guest' })).toHaveAttribute('href', '/');
  });

  it('renders restricted page content for admins', () => {
    renderWithAuth(
      <AdminPageGate feature="admin.page">
        <div>Admin Dashboard Body</div>
      </AdminPageGate>,
      ADMIN_SESSION,
    );

    expect(screen.getByText('Admin Dashboard Body')).toBeInTheDocument();
  });
});

describe('Sidebar admin filtering', () => {
  beforeEach(() => {
    navMock.pathname = '/overview';
    localStorage.clear();
  });

  it('does not advertise /admin or render Sign out in the sidebar', () => {
    const { unmount } = renderWithAuth(<Sidebar />, GUEST_SESSION);
    const guestNav = screen.getByRole('navigation', { name: 'Sidebar', hidden: true });
    expect(within(guestNav).queryByRole('link', { name: /Access & Session/, hidden: true })).not.toBeInTheDocument();
    expect(within(guestNav).queryByRole('link', { name: /^Admin$/, hidden: true })).not.toBeInTheDocument();
    unmount();

    renderWithAuth(<Sidebar />, ADMIN_SESSION);
    const nav = screen.getByRole('navigation', { name: 'Sidebar', hidden: true });
    expect(within(nav).queryByRole('link', { name: /Access & Session/, hidden: true })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Sign out' })).not.toBeInTheDocument();
  });
});

describe('AdminSessionBadge', () => {
  beforeEach(() => {
    navMock.pathname = '/overview';
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('renders nothing for guests and on /admin', () => {
    const { unmount } = renderWithAuth(<AdminSessionBadge />, GUEST_SESSION);
    expect(screen.queryByRole('region', { name: 'Admin session' })).not.toBeInTheDocument();
    unmount();

    navMock.pathname = '/admin';
    renderWithAuth(<AdminSessionBadge />, ADMIN_SESSION);
    expect(screen.queryByRole('region', { name: 'Admin session' })).not.toBeInTheDocument();
  });

  it('renders the signed-in admin badge and signs out on click', async () => {
    const user = userEvent.setup();
    const fetchMock = vi.fn(async (input: RequestInfo) => {
      const url = String(input);
      if (url.includes('/api/auth/logout')) {
        return new Response(JSON.stringify({ ok: true }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response(JSON.stringify(GUEST_SESSION), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    });
    vi.stubGlobal('fetch', fetchMock);

    renderWithAuth(<AdminSessionBadge />, ADMIN_SESSION);
    const badge = screen.getByRole('region', { name: 'Admin session' });
    expect(within(badge).getByRole('link', { name: 'kyle' })).toHaveAttribute('href', '/admin');

    await user.click(within(badge).getByRole('button', { name: 'Sign out' }));
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/auth/logout',
      expect.objectContaining({ method: 'POST' }),
    );
    await waitFor(() => {
      expect(screen.queryByRole('region', { name: 'Admin session' })).not.toBeInTheDocument();
    });
  });
});

describe('AdminPage', () => {
  beforeEach(() => {
    navMock.pathname = '/admin';
    navMock.searchParams = new URLSearchParams('next=/overview');
    navMock.push.mockReset();
  });

  afterEach(() => {
    navMock.searchParams = new URLSearchParams();
    vi.unstubAllGlobals();
  });

  it('shows a sign-in form, never a create-account form', () => {
    renderWithAuth(<AdminPage />, GUEST_SESSION);
    expect(screen.getByRole('heading', { name: 'Sign in' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Create admin account' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Create account' })).not.toBeInTheDocument();
  });

  it('submits username and password and stays on /admin when next is /admin', async () => {
    const user = userEvent.setup();
    navMock.searchParams = new URLSearchParams();
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo) => {
        const url = String(input);
        if (url.includes('/api/admin/status')) {
          return new Response(
            JSON.stringify({
              user: { role: 'admin', name: 'kyle' },
              policies: [{ key: 'admin.page', access: 'admin', description: 'Admin page' }],
            }),
            { status: 200, headers: { 'Content-Type': 'application/json' } },
          );
        }
        return new Response(
          JSON.stringify({
            mode: 'authenticated',
            authenticated: true,
            is_admin: true,
            user: { role: 'admin', name: 'kyle' },
            features: ADMIN_SESSION.features,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }),
    );

    renderWithAuth(<AdminPage />, CONFIGURED_GUEST);
    await user.type(screen.getByLabelText('Username'), 'kyle');
    await user.type(screen.getByLabelText('Password'), 'correct-horse-battery');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(vi.mocked(fetch)).toHaveBeenCalledWith(
      '/api/auth/login',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ username: 'kyle', password: 'correct-horse-battery' }),
      }),
    );
    expect(navMock.push).not.toHaveBeenCalled();
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Access Control & Session' })).toBeInTheDocument();
    });
  });
});
