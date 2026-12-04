import { useId, useState } from 'react';
import type { FormEvent } from 'react';
import { ArrowRight, CircleAlert, Info } from 'lucide-react';
import { Link, Navigate, useLocation } from 'react-router';

import { errorMessage, login, register, takeNotice } from '../api';
import { usePageTitle } from '../hooks/usePageTitle';
import { useSession } from '../hooks/useSession';

const MIN_PASSWORD = 8;

export function AuthPage({ mode }: { mode: 'login' | 'register' }) {
  const isRegister = mode === 'register';
  usePageTitle(isRegister ? 'Register' : 'Log in');
  const id = useId();
  const session = useSession();
  const location = useLocation();
  const [notice] = useState(() => takeNotice());
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (session) {
    // New accounts start at the profile, because every result depends on it.
    const from = (location.state as { from?: string } | null)?.from;
    return <Navigate to={isRegister ? '/profile' : (from ?? '/discover')} replace />;
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const address = email.trim();
    if (!/^\S+@\S+\.\S+$/.test(address)) return setError('Enter a valid email address.');
    if (!password) return setError('Enter your password.');
    if (isRegister && password.length < MIN_PASSWORD) return setError(`Use a password of at least ${MIN_PASSWORD} characters.`);
    if (isRegister && password !== confirm) return setError('The two passwords do not match.');
    setBusy(true);
    setError(null);
    try {
      await (isRegister ? register(address, password) : login(address, password));
    } catch (failure) {
      setError(errorMessage(failure));
      setBusy(false);
    }
  }

  return (
    <div className="auth">
      <div className="auth-head">
        <h1>{isRegister ? 'Create an account' : 'Log in'}</h1>
        <p className="muted">
          {isRegister
            ? 'Start with your profile, then validate an idea or let the agents find some for you.'
            : 'Welcome back. Log in to see your ideas and verdicts.'}
        </p>
      </div>
      {notice && (
        <p className="callout tone-warn notice" role="status">
          <Info size={16} aria-hidden="true" />
          {notice}
        </p>
      )}
      <form className="form" onSubmit={(event) => void submit(event)} noValidate>
        <div className="field">
          <label htmlFor={`${id}-email`}>Email</label>
          <input
            id={`${id}-email`}
            type="email"
            autoComplete="email"
            placeholder="you@university.edu"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />
        </div>
        <div className="field">
          <label htmlFor={`${id}-password`}>Password</label>
          <input
            id={`${id}-password`}
            type="password"
            autoComplete={isRegister ? 'new-password' : 'current-password'}
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            aria-describedby={isRegister ? `${id}-password-hint` : undefined}
            required
          />
          {isRegister && (
            <p className="hint" id={`${id}-password-hint`}>
              At least {MIN_PASSWORD} characters.
            </p>
          )}
        </div>
        {isRegister && (
          <div className="field">
            <label htmlFor={`${id}-confirm`}>Repeat password</label>
            <input
              id={`${id}-confirm`}
              type="password"
              autoComplete="new-password"
              value={confirm}
              onChange={(event) => setConfirm(event.target.value)}
              required
            />
          </div>
        )}
        {error && (
          <p className="field-error" role="alert">
            <CircleAlert size={16} />
            {error}
          </p>
        )}
        <button type="submit" className="primary large" disabled={busy}>
          {busy ? 'Please wait…' : isRegister ? 'Register' : 'Log in'}
          {!busy && <ArrowRight size={16} />}
        </button>
      </form>
      <p className="auth-switch">
        {isRegister ? (
          <>
            Already have an account? <Link to="/login">Log in</Link>
          </>
        ) : (
          <>
            New here? <Link to="/register">Create an account</Link>
          </>
        )}
      </p>
    </div>
  );
}
