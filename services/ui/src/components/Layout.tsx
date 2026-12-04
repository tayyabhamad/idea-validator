import { Navigate, NavLink, Outlet, useLocation } from 'react-router';

import { logout } from '../api';
import { useSession } from '../hooks/useSession';

const NAV = [
  { to: '/discover', label: 'Discover' },
  { to: '/validate', label: 'Validate' },
  { to: '/history', label: 'History' },
  { to: '/compare', label: 'Compare' },
  { to: '/profile', label: 'Profile' },
];

/** Pages behind the login. Without a session (never logged in, logged out, or a 401) go to /login. */
export function RequireAuth() {
  const session = useSession();
  const location = useLocation();
  if (!session) return <Navigate to="/login" replace state={{ from: location.pathname + location.search }} />;
  return <Outlet />;
}

export function Layout() {
  const session = useSession();
  return (
    <>
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <header className="site-header">
        <p className="brand">Idea Validator</p>
        {session && (
          <>
            <nav aria-label="Main">
              <ul>
                {NAV.map((item) => (
                  <li key={item.to}>
                    <NavLink to={item.to}>{item.label}</NavLink>
                  </li>
                ))}
              </ul>
            </nav>
            <div className="account">
              {session.email && <span className="muted">{session.email}</span>}
              <button type="button" onClick={logout}>
                Log out
              </button>
            </div>
          </>
        )}
      </header>
      <main id="main" tabIndex={-1}>
        <Outlet />
      </main>
    </>
  );
}
