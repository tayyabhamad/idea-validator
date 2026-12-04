import {
  BadgeCheck,
  ChevronDown,
  ChevronRight,
  ClipboardCheck,
  Compass,
  GitCompareArrows,
  History,
  LogOut,
  Menu,
  Scale,
  ShieldCheck,
  UserRound,
  X,
} from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import type { RefObject } from 'react';
import { Link, Navigate, NavLink, Outlet, useLocation } from 'react-router';

import { logout } from '../api';
import { useSession } from '../hooks/useSession';
import { Logo } from './Logo';
import { ThemeChoices, ThemeToggle } from './ThemeToggle';
import { Toaster } from './Toast';

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  /** Other pages that belong to this section, so the entry stays highlighted there. */
  also?: RegExp;
}

const NAV: NavItem[] = [
  { to: '/discover', label: 'Discover', icon: Compass },
  { to: '/validate', label: 'Validate', icon: ClipboardCheck },
  { to: '/history', label: 'History', icon: History, also: /^\/(ideas|runs)\// },
  { to: '/compare', label: 'Compare', icon: GitCompareArrows },
  { to: '/profile', label: 'Profile', icon: UserRound },
];

interface Crumb {
  label: string;
  to?: string;
}

function crumbsFor(pathname: string): Crumb[] {
  if (pathname.startsWith('/ideas/')) return [{ label: 'History', to: '/history' }, { label: 'Verdict card' }];
  if (/^\/runs\/[^/]+\/trace/.test(pathname)) return [{ label: 'History', to: '/history' }, { label: 'Run trace' }];
  const item = NAV.find((entry) => pathname === entry.to || pathname.startsWith(`${entry.to}/`));
  return [{ label: item?.label ?? 'Page not found' }];
}

/** Pages behind the login. Without a session (never logged in, logged out, or a 401) go to /login. */
export function RequireAuth() {
  const session = useSession();
  const location = useLocation();
  if (!session) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  return <Outlet />;
}

function Brand() {
  return (
    <Link to="/" className="brand">
      <Logo />
      Idea Validator
    </Link>
  );
}

/** Close a popover or drawer on Escape and on a press outside `ref`. */
function useDismiss(open: boolean, ref: RefObject<HTMLElement | null>, close: () => void): void {
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') close();
    };
    const onPress = (event: PointerEvent) => {
      if (ref.current && event.target instanceof Node && !ref.current.contains(event.target)) close();
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('pointerdown', onPress);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('pointerdown', onPress);
    };
  }, [open, ref, close]);
}

function UserMenu({ email }: { email: string }) {
  const location = useLocation();
  // Open only on the page it was opened on: following a link closes it.
  const [openAt, setOpenAt] = useState<string | null>(null);
  const open = openAt === location.key;
  const ref = useRef<HTMLDivElement>(null);
  useDismiss(open, ref, () => setOpenAt(null));

  return (
    <div className="user-menu" ref={ref}>
      <button
        type="button"
        className="user-btn"
        aria-expanded={open}
        aria-haspopup="true"
        aria-label={email ? `Account menu, ${email}` : 'Account menu'}
        onClick={() => setOpenAt(open ? null : location.key)}
      >
        <span className="avatar" aria-hidden="true">
          {email.charAt(0) || <UserRound size={15} />}
        </span>
        {email && <span className="user-email">{email}</span>}
        <ChevronDown size={15} />
      </button>
      {open && (
        <div className="popover">
          <div className="popover-head">
            <span className="hint">Signed in as</span>
            <strong>{email || 'your account'}</strong>
          </div>
          <ThemeChoices />
          <hr />
          <Link to="/profile" className="popover-item">
            <UserRound size={16} />
            Profile
          </Link>
          <button type="button" className="popover-item" onClick={logout}>
            <LogOut size={16} />
            Log out
          </button>
        </div>
      )}
    </div>
  );
}

function AppShell({ email }: { email: string }) {
  const location = useLocation();
  const [navOpenAt, setNavOpenAt] = useState<string | null>(null);
  const navOpen = navOpenAt === location.key;
  const sidebarRef = useRef<HTMLElement>(null);
  useDismiss(navOpen, sidebarRef, () => setNavOpenAt(null));
  const crumbs = crumbsFor(location.pathname);

  return (
    <div className="shell" data-nav={navOpen ? 'open' : 'closed'}>
      <aside className="sidebar" ref={sidebarRef}>
        <div className="sidebar-head">
          <Brand />
          <button type="button" className="icon-btn sidebar-close" aria-label="Close the menu" onClick={() => setNavOpenAt(null)}>
            <X size={18} />
          </button>
        </div>
        <nav aria-label="Main">
          <p className="eyebrow nav-label">Workspace</p>
          <ul>
            {NAV.map(({ to, label, icon: Icon, also }) => (
              <li key={to}>
                <NavLink to={to} className={({ isActive }) => `nav-link${isActive || also?.test(location.pathname) ? ' is-active' : ''}`}>
                  <Icon size={18} />
                  {label}
                </NavLink>
              </li>
            ))}
          </ul>
        </nav>
        <div className="sidebar-note">
          <strong>
            <ShieldCheck size={16} />
            Rules decide
          </strong>
          Agents gather and score the evidence. A rule engine gives the verdict, never a model.
        </div>
      </aside>
      <div className="nav-backdrop" aria-hidden="true" />

      <div className="shell-main">
        <header className="topbar">
          <button
            type="button"
            className="icon-btn menu-btn"
            aria-label="Open the menu"
            aria-expanded={navOpen}
            onClick={() => setNavOpenAt(location.key)}
          >
            <Menu size={20} />
          </button>
          <nav className="crumbs" aria-label="Breadcrumb">
            <ol>
              {crumbs.map((crumb, index) => (
                <li key={crumb.label} aria-current={index === crumbs.length - 1 ? 'location' : undefined}>
                  {index > 0 && <ChevronRight size={14} />}
                  {crumb.to ? <Link to={crumb.to}>{crumb.label}</Link> : crumb.label}
                </li>
              ))}
            </ol>
          </nav>
          <div className="topbar-actions">
            <ThemeToggle />
            <UserMenu email={email} />
          </div>
        </header>
        <main id="main" tabIndex={-1}>
          <div className="page">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  );
}

const POINTS: { icon: LucideIcon; title: string; text: string }[] = [
  { icon: BadgeCheck, title: 'Evidence first', text: 'Every score cites the sources it was read from. No source, no score.' },
  { icon: Scale, title: 'Rules decide', text: 'A rule engine gives GO, PIVOT or NO-GO. Models only gather and score evidence.' },
  { icon: UserRound, title: 'Fits you', text: 'Ideas are checked against your skills, your hours and your goal.' },
];

function AuthShell() {
  return (
    <div className="auth-shell">
      <aside className="auth-aside" aria-label="About Idea Validator">
        <Brand />
        <div className="auth-pitch">
          <h2>Know if an idea is worth building, before you build it.</h2>
          <p>Describe a project idea and get a clear verdict with the evidence behind every score.</p>
          <ul className="auth-points">
            {POINTS.map(({ icon: Icon, title, text }) => (
              <li key={title}>
                <span className="point-icon" aria-hidden="true">
                  <Icon size={18} />
                </span>
                <span>
                  <strong>{title}</strong>
                  {text}
                </span>
              </li>
            ))}
          </ul>
        </div>
        <p className="auth-foot">Six dimensions. Four gates. One verdict you can check.</p>
      </aside>
      <div className="auth-main">
        <div className="auth-top">
          <Brand />
          <ThemeToggle />
        </div>
        <main id="main" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
    </div>
  );
}

export function Layout() {
  const session = useSession();
  return (
    <>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      {session ? <AppShell email={session.email} /> : <AuthShell />}
      <Toaster />
    </>
  );
}
