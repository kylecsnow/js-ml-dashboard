import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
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
import AuthCornerLink from '../../app/components/auth/AuthCornerLink';
import Sidebar from '../../app/components/Sidebar';
import LoginPage from '../../app/login/page';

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
  login_configured: true,
  user: { role: 'admin', name: 'Admin' },
  features: {
    'admin.page': true,
    'schemas.write': true,
    'chat.dataset_generator': true,
  },
};

const CONFIGURED_GUEST: AuthSession = {
  ...GUEST_SESSION,
  login_configured: true,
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
    expect(buildLoginHref('/admin')).toBe('/login?next=%2Fadmin');
    expect(buildLoginHref('/')).toBe('/login');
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
      '/login?next=%2Fdataset-generator',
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
    expect(navMock.push).toHaveBeenCalledWith('/login?next=%2Fdataset-generator');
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
    expect(screen.getByRole('link', { name: 'Sign in' })).toHaveAttribute(
      'href',
      '/login?next=%2Fadmin',
    );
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

describe('AuthCornerLink and Sidebar admin filtering', () => {
  beforeEach(() => {
    navMock.pathname = '/overview';
    localStorage.clear();
  });

  it('renders a subtle Sign in link for guests and admin status for admins', () => {
    const { unmount } = renderWithAuth(<AuthCornerLink />, GUEST_SESSION);
    expect(screen.getByRole('link', { name: 'Admin sign in' })).toHaveAttribute('href', '/login');
    unmount();

    renderWithAuth(<AuthCornerLink />, ADMIN_SESSION);
    expect(screen.getByRole('link', { name: 'Admin' })).toHaveAttribute('href', '/admin');
    expect(screen.getByRole('button', { name: 'Sign out' })).toBeInTheDocument();
  });

  it('reveals the Admin sidebar section only to admins', () => {
    const { unmount } = renderWithAuth(<Sidebar />, GUEST_SESSION);
    const guestNav = screen.getByRole('navigation', { name: 'Sidebar', hidden: true });
    expect(
      within(guestNav).queryByRole('link', { name: /Access & Session/, hidden: true }),
    ).not.toBeInTheDocument();
    unmount();

    renderWithAuth(<Sidebar />, ADMIN_SESSION);
    const nav = screen.getByRole('navigation', { name: 'Sidebar', hidden: true });
    expect(within(nav).getByRole('link', { name: /Access & Session/, hidden: true })).toHaveAttribute(
      'href',
      '/admin',
    );
  });
});

describe('LoginPage', () => {
  beforeEach(() => {
    navMock.pathname = '/login';
    navMock.searchParams = new URLSearchParams('next=/admin');
    navMock.push.mockReset();
  });

  afterEach(() => {
    navMock.searchParams = new URLSearchParams();
    vi.unstubAllGlobals();
  });

  it('shows setup guidance when sign-in is not configured', () => {
    renderWithAuth(<LoginPage />, GUEST_SESSION);
    expect(screen.getByText(/Admin sign-in is not configured/i)).toBeInTheDocument();
  });

  it('submits the passphrase and redirects on success', async () => {
    const user = userEvent.setup();
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        new Response(
          JSON.stringify({
            mode: 'authenticated',
            authenticated: true,
            is_admin: true,
            login_configured: true,
            user: { role: 'admin', name: 'Admin' },
            features: ADMIN_SESSION.features,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      ),
    );

    renderWithAuth(<LoginPage />, CONFIGURED_GUEST);
    await user.type(screen.getByLabelText('Admin passphrase'), 'correct-horse-battery');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));

    expect(vi.mocked(fetch)).toHaveBeenCalledWith(
      '/api/auth/login',
      expect.objectContaining({
        method: 'POST',
        body: JSON.stringify({ password: 'correct-horse-battery' }),
      }),
    );
    expect(navMock.push).toHaveBeenCalledWith('/admin');
  });
});
